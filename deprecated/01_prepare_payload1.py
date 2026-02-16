"""
01_prepare_payload.py

Genera un JSONL listo para ingestión en Azure AI Search a partir del output del ETL local:
- output/embeddings.parquet   (metadata + embedding + ruta al chunk .txt)
- output/chunks_store/...     (texto real de cada chunk)

Salida:
- output/ai_search_documents.jsonl   (una línea JSON por chunk)

Este paso NO requiere Azure. Es "on-prem" (tu PC).
"""
# Recodificado el miércoles 11/02/2026 <================
from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any

import pandas as pd


# ----------------------------
# Rutas estándar del proyecto
# ----------------------------
BASE_DIR = Path(__file__).resolve().parents[2]  # .../etl_graphrag_mvp
OUTPUT_DIR = BASE_DIR / "output"

PARQUET_IN = OUTPUT_DIR / "embeddings.parquet"
JSONL_OUT = OUTPUT_DIR / "ai_search_documents.jsonl"

# ACL CSV (FUENTE DE VERDAD)
ACL_CSV = BASE_DIR / "acl_mapping.csv"


# -------------------------------------------------------------------
# Normalizador robusto: allowed_groups -> list[str]
# (soporta: list real, numpy array, "G_A;G_B", "['G_A','G_B']", etc.)
# -------------------------------------------------------------------
def _ensure_list_allowed_groups(value: Any) -> list[str]:
    """
    Convierte allowed_groups a lista de strings, sea cual sea el formato de entrada.
    """

    if value is None:
        return []

    # Caso 0: numpy array / pandas series -> list
    if hasattr(value, "tolist"):
        value = value.tolist()

    # Caso 1: ya es lista/tupla/set
    if isinstance(value, (list, tuple, set)):
        out: list[str] = []
        for x in value:
            s = str(x).strip()
            if not s:
                continue

            # Si el elemento viene como string tipo "['G_GENERAL','X']"
            if s.startswith("[") and s.endswith("]"):
                # 1) intento Python literal
                try:
                    parsed = ast.literal_eval(s)
                    if isinstance(parsed, list):
                        out.extend([str(i).strip() for i in parsed if str(i).strip()])
                        continue
                except Exception:
                    pass

                # 2) intento JSON (tolerando comillas simples)
                try:
                    parsed = json.loads(s.replace("'", '"'))
                    if isinstance(parsed, list):
                        out.extend([str(i).strip() for i in parsed if str(i).strip()])
                        continue
                except Exception:
                    pass

            out.append(s)

        # quita duplicados preservando orden
        seen = set()
        dedup = []
        for g in out:
            if g not in seen:
                seen.add(g)
                dedup.append(g)
        return dedup

    # Caso 2: string
    if isinstance(value, str):
        v = value.strip()
        if not v:
            return []

        # Si parece lista en string
        if v.startswith("[") and v.endswith("]"):
            # 1) Python literal
            try:
                parsed = ast.literal_eval(v)
                if isinstance(parsed, list):
                    return [str(i).strip() for i in parsed if str(i).strip()]
            except Exception:
                pass

            # 2) JSON
            try:
                parsed = json.loads(v.replace("'", '"'))
                if isinstance(parsed, list):
                    return [str(i).strip() for i in parsed if str(i).strip()]
            except Exception:
                pass

        # Separadores típicos
        if ";" in v:
            return [x.strip() for x in v.split(";") if x.strip()]
        if "," in v:
            return [x.strip() for x in v.split(",") if x.strip()]

        # Un solo grupo
        return [v]

    # Caso 3: fallback
    s = str(value).strip()
    return [s] if s else []


def _read_text_file(path: Path) -> str:
    if not path.exists():
        raise FileNotFoundError(f"No existe text_store_path: {path}")
    return path.read_text(encoding="utf-8", errors="replace")


# ---------------------------------------------------------
# ACL: carga CSV como FUENTE DE VERDAD para allowed_groups
# CSV esperado (tu archivo):
#   rule_type,pattern,allowed_groups
#   area,Administración CieP3,"G_SST,G_DIRECCION"
# ---------------------------------------------------------
def _load_acl_mapping_csv(csv_path: Path) -> dict[str, set[str]]:
    import csv

    if not csv_path.exists():
        raise FileNotFoundError(f"No existe ACL CSV: {csv_path.resolve()}")

    acl_map: dict[str, set[str]] = {}

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rule_type = (row.get("rule_type") or "").strip().lower()
            pattern = (row.get("pattern") or "").strip()
            allowed_raw = row.get("allowed_groups")

            # Por ahora solo usamos reglas exactas por área
            if rule_type != "area" or not pattern:
                continue

            groups = set(_ensure_list_allowed_groups(allowed_raw))
            acl_map[pattern] = groups

    return acl_map


def _allowed_groups_for_area(area: str, acl_map: dict[str, set[str]]) -> set[str]:
    # match exacto area -> grupos
    if not area:
        return set()
    return set(acl_map.get(area, set()))


def main() -> None:
    if not PARQUET_IN.exists():
        raise FileNotFoundError(f"No existe {PARQUET_IN}. Primero genera embeddings.parquet.")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # 1) cargar parquet
    df = pd.read_parquet(PARQUET_IN)

    # 2) cargar ACL CSV (FUENTE DE VERDAD)
    acl_map = _load_acl_mapping_csv(ACL_CSV)

    written = 0

    with JSONL_OUT.open("w", encoding="utf-8") as f:
        for _, row in df.iterrows():
            chunk_id = str(row["chunk_id"])
            doc_id = str(row["doc_id"])
            area = str(row["area"])
            rel_path = str(row["rel_path"])
            source_path = str(row["source_path"])
            page = int(row["page"]) if row.get("page") is not None else 0
            section = str(row["section"]) if row.get("section") is not None else ""

            # A) allowed_groups "crudo" desde parquet (por si acaso)
            allowed_groups_row = _ensure_list_allowed_groups(row.get("allowed_groups"))

            # B) allowed_groups desde CSV (FUENTE DE VERDAD)
            allowed_from_csv = _allowed_groups_for_area(area, acl_map)

            # C) Si hay regla en CSV para esa area, MANDA el CSV
            if allowed_from_csv:
                allowed_groups = sorted(list(allowed_from_csv))
            else:
                allowed_groups = allowed_groups_row

            # Leer el texto chunk
            text_path = Path(str(row["text_store_path"]))
            content = _read_text_file(text_path)

            # Embedding
            embedding = row["embedding"]
            if hasattr(embedding, "tolist"):
                embedding = embedding.tolist()

            # DEBUG (solo primera fila para confirmar)
            if written == 0:
                print("DEBUG first row area =", area)
                print("DEBUG allowed_groups (parquet) =", allowed_groups_row)
                print("DEBUG allowed_groups (CSV/FUENTE) =", sorted(list(allowed_from_csv)) if allowed_from_csv else [])
                print("DEBUG allowed_groups (final) =", allowed_groups)
                print("DEBUG text_store_path =", str(text_path))

            doc: dict[str, Any] = {
                "id": chunk_id,
                "doc_id": doc_id,
                "area": area,
                "rel_path": rel_path,
                "source_path": source_path,
                "page": page,
                "section": section,
                "allowed_groups": allowed_groups,   # <-- aquí queda bien (list[str])
                "content": content,
                "contentVector": embedding,
            }

            f.write(json.dumps(doc, ensure_ascii=False) + "\n")
            written += 1

    print(f"[OK] JSONL generado: {JSONL_OUT}")
    print(f"[OK] Documentos (chunks) escritos: {written}")
    print("[Siguiente] Paso 2/3: sube documentos a Azure (03_upload_documents.py).")


if __name__ == "__main__":
    main()
