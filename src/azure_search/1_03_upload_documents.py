"""
03_upload_documents.py

Sube los chunks (documentos) a Azure AI Search desde:
- output/ai_search_documents.jsonl

Requiere:
- AZURE_SEARCH_ENDPOINT
- AZURE_SEARCH_ADMIN_KEY
- AZURE_SEARCH_INDEX

Permite batch upload para evitar payloads enormes.
"""

from __future__ import annotations

import os
import json
from pathlib import Path
from typing import List, Dict, Any

import requests
from tqdm import tqdm


PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_DIR = PROJECT_ROOT / "output"
JSONL_IN = OUTPUT_DIR / "ai_search_documents.jsonl"


def chunk_list(items: List[Dict[str, Any]], size: int) -> List[List[Dict[str, Any]]]:
    """Divide una lista en sublistas de tamaño 'size'."""
    return [items[i:i + size] for i in range(0, len(items), size)]


def main() -> None:
    endpoint = os.getenv("AZURE_SEARCH_ENDPOINT", "").rstrip("/")
    admin_key = os.getenv("AZURE_SEARCH_ADMIN_KEY", "")
    index_name = os.getenv("AZURE_SEARCH_INDEX", "cie-manuales-v1")
    api_version = os.getenv("AZURE_SEARCH_API_VERSION", "2023-11-01")

    if not endpoint or not admin_key:
        raise RuntimeError("Faltan AZURE_SEARCH_ENDPOINT o AZURE_SEARCH_ADMIN_KEY en el entorno.")

    if not JSONL_IN.exists():
        raise FileNotFoundError(f"No existe {JSONL_IN}. Ejecuta primero 01_prepare_payload.py")

    # Leer JSONL completo
    docs: List[Dict[str, Any]] = []
    with JSONL_IN.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                docs.append(json.loads(line))

    if not docs:
        raise RuntimeError("JSONL está vacío. Revisa tu pipeline ETL local.")

    # Azure AI Search usa endpoint /docs/index para subir docs (acciones mergeOrUpload)
    url = f"{endpoint}/indexes/{index_name}/docs/index?api-version={api_version}"
    headers = {"Content-Type": "application/json", "api-key": admin_key}

    # Batch size recomendado: 500 o menos. Con vectores grandes, baja a 100-200.
    batch_size = int(os.getenv("AZURE_SEARCH_BATCH_SIZE", "100"))

    # Envolver cada doc con acción
    def wrap_action(d: Dict[str, Any]) -> Dict[str, Any]:
        d["@search.action"] = "mergeOrUpload"  # reingesta segura
       # d["@search.action"] = "upload"
        return d

    batches = chunk_list([wrap_action(d) for d in docs], batch_size)

    for i, batch in enumerate(tqdm(batches, desc="Uploading batches")):
        payload = {"value": batch}
        resp = requests.post(url, headers=headers, data=json.dumps(payload))
        if resp.status_code not in (200, 201):
            raise RuntimeError(f"Error subiendo batch {i}: {resp.status_code}\n{resp.text}")

    print(f"[OK] Subida completada. Documentos: {len(docs)}")


if __name__ == "__main__":
    main()
