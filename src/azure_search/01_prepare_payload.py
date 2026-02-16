"""
01_prepare_payload.py (AJUSTADO A TU ÍNDICE DEL PORTAL)

Genera un JSONL listo para ingestión en Azure AI Search a partir del output del ETL local:
- output/embeddings.parquet   (metadata + embedding + ruta al chunk .txt)
- output/chunks_store/...     (texto real de cada chunk)

Salida:
- output/ai_search_documents.jsonl   (una línea JSON por chunk)

IMPORTANTE (Arquitectura Fase 1):
- NO subimos PDFs a Azure.
- Subimos "documentos de índice": content + content_vector + metadata (source_document, page, etc.).
- source_document debe ser la ruta RELATIVA dentro de input_pdfs para que el visor on-prem pueda abrirlo.

ACL:
- acl_mapping.csv es FUENTE DE VERDAD para allowed_groups.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any
import os

import pandas as pd


# ----------------------------
# Rutas estándar del proyecto
# ----------------------------
BASE_DIR = Path(__file__).resolve().parents[2]
OUTPUT_DIR = BASE_DIR / "output"

PARQUET_IN = OUTPUT_DIR / "embeddings.parquet"
JSONL_OUT = OUTPUT_DIR / "ai_search_documents.jsonl"

# ACL CSV (FUENTE DE VERDAD)
ACL_CSV = BASE_DIR / "acl_mapping.csv"


# -------------------------------------------------------------------
# Normalizador robusto: allowed_groups -> list[str]
# -------------------------------------------------------------------
def _ensure_list_allowed_groups(value: Any) -> list[str]:
    if value is None:
        return []

    if hasattr(value, "tolist"):
        value = value.tolist()

    if isinstance(value, (list, tuple, set)):
        out: list[str] = []
        for x in value:
            s = str(x).strip()
            if not s:
                continue
            if s.startswith("[") and s.endswith("]"):
                try:
                    parsed = ast.literal_eval(s)
                    if isinstance(parsed, list):
                        out.extend([str(i).strip() for i in parsed if str(i).strip()])
                        continue
                except Exception:
                    pass
                try:
                    parsed = json.loads(s.replace("'", '"'))
                    if isinstance(parsed, list):
                        out.extend([str(i).strip() for i in parsed if str(i).strip()])
                        continue
                except Exception:
                    pass
            out.append(s)

        # dedup preservando orden
        seen = set()
        dedup = []
        for g in out:
            if g not in seen:
                seen.add(g)
                dedup.append(g)
        return dedup

    if isinstance(value, str):
        v = value.strip()
        if not v:
            return []
        if v.startswith("[") and v.endswith("]"):
            try:
                parsed = ast.literal_eval(v)
                if isinstance(parsed, list):
                    return [str(i).strip() for i in parsed if str(i).strip()]
            except Exception:
                pass
            try:
                parsed = json.loads(v.replace("'", '"'))
                if isinstance(parsed, list):
                    return [str(i).strip() for i in parsed if str(i).strip()]
            except Exception:
                pass

        if ";" in v:
            return [x.strip() for x in v.split(";") if x.strip()]
        if "," in v:
            return [x.strip() for x in v.split(",") if x.strip()]
        return [v]

    s = str(value).strip()
    return [s] if s else []


def _read_text_file(path: Path) -> str:
    if not path.exists():
        raise FileNotFoundError(f"No existe text_store_path: {path}")
    return path.read_text(encoding="utf-8", errors="replace")


# ---------------------------------------------------------
# ACL: carga CSV como FUENTE DE VERDAD para allowed_groups
# CSV esperado:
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

            # Regla por área (match exacto)
            if rule_type != "area" or not pattern:
                continue

            groups = set(_ensure_list_allowed_groups(allowed_raw))
            acl_map[pattern] = groups

    return acl_map


def _allowed_groups_for_area(area: str, acl_map: dict[str, set[str]]) -> set[str]:
    return set(acl_map.get(area, set())) if area else set()


def main() -> None:
    if not PARQUET_IN.exists():
        raise FileNotFoundError(f"No existe {PARQUET_IN}. Primero genera embeddings.parquet.")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    df = pd.read_parquet(PARQUET_IN)

    # Cargar ACL CSV (FUENTE DE VERDAD)
    acl_map = _load_acl_mapping_csv(ACL_CSV)

    written = 0

    with JSONL_OUT.open("w", encoding="utf-8") as f:
        for _, row in df.iterrows():
            # ====== Datos base desde parquet ======
            # Nota: tus columnas exactas vienen de tu ETL local.
            # Ajustamos lo mínimo para alinear con el índice del portal.
            area = str(row.get("area") or "").strip()

            # Este campo en tu parquet hoy se llama rel_path.
            # Lo usamos como source_document porque el visor on-prem lo necesita.
            source_document = str(row.get("rel_path") or "").strip()

            # page debe ser int
            page = int(row["page"]) if row.get("page") is not None else 0

            # chunk_id: en tu parquet viene como chunk_id (string/num). Lo forzamos a int si se puede.
            raw_chunk = row.get("chunk_id")
            try:
                chunk_id = int(raw_chunk)
            except Exception:
                # fallback: si viene con formato raro, lo dejamos en 0 y que el id mantenga unicidad
                chunk_id = 0

            # id (key del índice): debe ser string único
            # Recomendación: determinista y estable
            # doc_id = f"{source_document}#p{page}#c{chunk_id}" <======= 11/02/26 se rempleza esta linea la usar Azure de CIE
            import base64

            def _b64url(s: str) -> str:
                """
                Base64 URL-safe sin '=' final.
                Devuelve solo [A-Za-z0-9_-] (válido para Azure Search key).
                """
                b = s.encode("utf-8", errors="ignore")
                return base64.urlsafe_b64encode(b).decode("ascii").rstrip("=")

            safe_doc = _b64url(source_document)
            doc_id = f"{safe_doc}_p{page}_c{chunk_id}"
            # ====================================================================

            # allowed_groups: parquet vs CSV (CSV manda si existe regla)
            allowed_groups_row = _ensure_list_allowed_groups(row.get("allowed_groups"))
            allowed_from_csv = _allowed_groups_for_area(area, acl_map)
            allowed_groups = sorted(list(allowed_from_csv)) if allowed_from_csv else allowed_groups_row

            # content: leer chunk real desde text_store_path
            text_path = Path(str(row["text_store_path"]))
            content = _read_text_file(text_path)

            # embedding: vector 1536 (text-embedding-3-small)
            embedding = row["embedding"]
            if hasattr(embedding, "tolist"):
                embedding = embedding.tolist()

            # file_name derivado de source_document
            file_name = os.path.basename(source_document)

            # ====== Documento final (schema EXACTO del índice en Azure) ======
            doc = {
                "id": doc_id,
                "content": content,
                "content_vector": embedding,

                "source_document": source_document,
                "file_name": file_name,
                "page": page,
                "chunk_id": chunk_id,

                "area": area,
                "allowed_groups": allowed_groups,
            }

            # DEBUG primera fila
            if written == 0:
                print("DEBUG first doc:")
                print(json.dumps(doc, ensure_ascii=False, indent=2)[:1200])

            f.write(json.dumps(doc, ensure_ascii=False) + "\n")
            written += 1

    print(f"[OK] JSONL generado: {JSONL_OUT}")
    print(f"[OK] Documentos (chunks) escritos: {written}")
    print("[Siguiente] Ejecuta 03_upload_documents.py para poblar el índice en Azure Search.")


if __name__ == "__main__":
    main()
