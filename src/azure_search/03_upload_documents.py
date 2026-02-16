# 03_upload_documents.py
"""
Sube los chunks (documentos) a Azure AI Search desde:
- output/ai_search_documents.jsonl

Mejoras:
- Carga .env automáticamente (python-dotenv)
- Valida contrato mínimo por documento
- Sube por lotes con mergeOrUpload
- Interpreta correctamente la respuesta de Azure:
  - Algunas versiones devuelven {"status": true/false}
  - Otras devuelven {"succeeded": true/false}
"""

from __future__ import annotations

import os
import json
from pathlib import Path
from typing import List, Dict, Any, Tuple

import requests
from tqdm import tqdm
from dotenv import load_dotenv

load_dotenv()  # <-- Lee variables desde .env en la raíz del proyecto


PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_DIR = PROJECT_ROOT / "output"
JSONL_IN = OUTPUT_DIR / "ai_search_documents.jsonl"

REQUIRED_FIELDS = [
    "id",
    "content",
    "content_vector",
    "source_document",
    "file_name",
    "page",
    "chunk_id",
    "area",
    "allowed_groups",
]


def chunk_list(items: List[Dict[str, Any]], size: int) -> List[List[Dict[str, Any]]]:
    return [items[i:i + size] for i in range(0, len(items), size)]


def validate_docs(docs: List[Dict[str, Any]]) -> Tuple[int, List[str]]:
    errors: List[str] = []
    bad = 0

    for idx, d in enumerate(docs):
        missing = [k for k in REQUIRED_FIELDS if k not in d]
        if missing:
            bad += 1
            if len(errors) < 10:
                errors.append(f"Doc #{idx} missing={missing} id={d.get('id')}")
            continue

        if not isinstance(d["allowed_groups"], list):
            bad += 1
            if len(errors) < 10:
                errors.append(f"Doc #{idx} allowed_groups no es lista. id={d.get('id')}")

        if not isinstance(d["content_vector"], list) or len(d["content_vector"]) == 0:
            bad += 1
            if len(errors) < 10:
                errors.append(f"Doc #{idx} content_vector vacío/no-lista. id={d.get('id')}")

    return bad, errors


def is_success_result(r: Dict[str, Any]) -> bool:
    """
    Azure puede devolver:
      - {"status": true/false, ...}
      - {"succeeded": true/false, ...}
    Consideramos éxito si cualquiera de esos es True.
    """
    if "status" in r:
        return bool(r["status"])
    if "succeeded" in r:
        return bool(r["succeeded"])
    # Si no viene ninguno, no asumimos error inmediatamente,
    # pero marcamos como fallo conservador.
    return False


def main() -> None:
    endpoint = os.getenv("AZURE_SEARCH_ENDPOINT", "").rstrip("/")
    admin_key = os.getenv("AZURE_SEARCH_ADMIN_KEY", "")
    index_name = os.getenv("AZURE_SEARCH_INDEX", "idx-rag-fase1")
    api_version = os.getenv("AZURE_SEARCH_API_VERSION", "2023-11-01")

    if not endpoint or not admin_key:
        raise RuntimeError("Faltan AZURE_SEARCH_ENDPOINT o AZURE_SEARCH_ADMIN_KEY (revisa tu .env).")

    if not JSONL_IN.exists():
        raise FileNotFoundError(f"No existe {JSONL_IN}. Ejecuta primero 01_prepare_payload.py")

    docs: List[Dict[str, Any]] = []
    with JSONL_IN.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                docs.append(json.loads(line))

    if not docs:
        raise RuntimeError("JSONL está vacío. Revisa tu pipeline.")

    bad, examples = validate_docs(docs)
    if bad > 0:
        raise RuntimeError(
            f"Hay {bad} documentos inválidos según el contrato. Ejemplos:\n" + "\n".join(examples)
        )

    url = f"{endpoint}/indexes/{index_name}/docs/index?api-version={api_version}"
    headers = {"Content-Type": "application/json", "api-key": admin_key}

    batch_size = int(os.getenv("AZURE_SEARCH_BATCH_SIZE", "100"))

    def wrap_action(d: Dict[str, Any]) -> Dict[str, Any]:
        d["@search.action"] = "mergeOrUpload"
        return d

    batches = chunk_list([wrap_action(d) for d in docs], batch_size)

    for i, batch in enumerate(tqdm(batches, desc="Uploading batches")):
        payload = {"value": batch}
        resp = requests.post(url, headers=headers, data=json.dumps(payload))

        if resp.status_code not in (200, 201):
            raise RuntimeError(f"Error subiendo batch {i}: {resp.status_code}\n{resp.text}")

        body = resp.json()

        # Si Azure trae resultados por doc, revisamos fallos reales
        if isinstance(body, dict) and "value" in body and isinstance(body["value"], list):
            failures = [r for r in body["value"] if not is_success_result(r)]
            if failures:
                sample = failures[:5]
                raise RuntimeError(
                    f"Azure reportó fallos REALES en batch {i}. Ejemplos (máx 5):\n{json.dumps(sample, indent=2)}"
                )

    print(f"[OK] Subida completada. Documentos: {len(docs)}")


if __name__ == "__main__":
    main()
