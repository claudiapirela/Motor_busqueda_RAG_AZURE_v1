"""
02_create_index.py

Crea un índice en Azure AI Search con:
- Campos para metadata (doc_id, area, page, etc.)
- Campo 'content' para texto
- Campo vector 'contentVector' (1536 dims) para vector search
- Campo 'allowed_groups' (colección) para filtrar seguridad

Requiere variables de entorno:
- AZURE_SEARCH_ENDPOINT   e.g. https://<service>.search.windows.net
- AZURE_SEARCH_ADMIN_KEY
- AZURE_SEARCH_INDEX      e.g. cie-manuales-v1

Nota: Esto no corre sin Azure.
"""
from dotenv import load_dotenv
load_dotenv()


from __future__ import annotations

import os
import json
import requests


def main() -> None:
    endpoint = os.getenv("AZURE_SEARCH_ENDPOINT", "").rstrip("/")
    admin_key = os.getenv("AZURE_SEARCH_ADMIN_KEY", "")
    index_name = os.getenv("AZURE_SEARCH_INDEX", "cie-manuales-v1")

    if not endpoint or not admin_key:
        raise RuntimeError("Faltan AZURE_SEARCH_ENDPOINT o AZURE_SEARCH_ADMIN_KEY en el entorno.")

    # API version relativamente estable para índices/vectores (puede cambiar según tu tenant)
    api_version = os.getenv("AZURE_SEARCH_API_VERSION", "2023-11-01")

    url = f"{endpoint}/indexes/{index_name}?api-version={api_version}"
    headers = {
        "Content-Type": "application/json",
        "api-key": admin_key,
    }

    # Definición de índice:
    # - id como key
    # - allowed_groups como Collection(Edm.String) para filtros
    # - contentVector como Collection(Edm.Single) con dimensiones 1536
    index_schema = {
        "name": index_name,
        "fields": [
            {"name": "id", "type": "Edm.String", "key": True, "filterable": True, "sortable": False, "facetable": False, "searchable": False},
            {"name": "doc_id", "type": "Edm.String", "filterable": True, "sortable": False, "facetable": True, "searchable": False},
            {"name": "area", "type": "Edm.String", "filterable": True, "sortable": True, "facetable": True, "searchable": True},
            {"name": "rel_path", "type": "Edm.String", "filterable": True, "sortable": False, "facetable": False, "searchable": True},
            {"name": "source_path", "type": "Edm.String", "filterable": False, "sortable": False, "facetable": False, "searchable": False},
            {"name": "page", "type": "Edm.Int32", "filterable": True, "sortable": True, "facetable": True, "searchable": False},
            {"name": "section", "type": "Edm.String", "filterable": True, "sortable": False, "facetable": True, "searchable": True},

            # Seguridad: lista de grupos permitidos
            {"name": "allowed_groups", "type": "Collection(Edm.String)", "filterable": True, "facetable": True, "searchable": False},

            # Texto
            {"name": "content", "type": "Edm.String", "searchable": True, "filterable": False, "sortable": False, "facetable": False},

            # Vector (1536 para text-embedding-3-small)
            {
                "name": "contentVector",
                "type": "Collection(Edm.Single)",
                "searchable": True,
                "filterable": False,
                "sortable": False,
                "facetable": False,
                "dimensions": 1536,
                "vectorSearchProfile": "vprofile",
            },
        ],
        "vectorSearch": {
            "profiles": [
                {"name": "vprofile", "algorithm": "hnsw"}
            ],
            "algorithms": [
                {
                    "name": "hnsw",
                    "kind": "hnsw",
                    "hnswParameters": {"m": 4, "efConstruction": 200, "efSearch": 100, "metric": "cosine"},
                }
            ],
        },
    }

    # PUT crea o reemplaza el índice.
    resp = requests.put(url, headers=headers, data=json.dumps(index_schema))
    if resp.status_code not in (200, 201):
        raise RuntimeError(f"Error creando índice: {resp.status_code}\n{resp.text}")

    print(f"[OK] Índice creado/actualizado: {index_name}")


if __name__ == "__main__":
    main()
