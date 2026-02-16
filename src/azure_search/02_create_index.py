# 02_create_index.py
"""
Crea (o recrea) un índice de Azure AI Search con un "contrato fijo" alineado
al payload generado por 01_prepare_payload.py.

Contrato por chunk:
- id (key)
- content (texto)
- content_vector (embedding / vector)
- source_document (trazabilidad; ej. rel_path del parquet)
- file_name (nombre del PDF)
- page (página origen)
- chunk_id (número de chunk)
- area (dominio funcional, ej. 'Portal del empleado')
- allowed_groups (ACL; Collection(String))

IMPORTANTE:
- Mantener nombres EXACTOS de campos, para que el rebuild sea repetible.
"""

from __future__ import annotations

import os
import json
import requests

from dotenv import load_dotenv
load_dotenv()  # carga variables desde .env al entorno del proceso


def main() -> None:
    endpoint = os.getenv("AZURE_SEARCH_ENDPOINT", "").rstrip("/")
    admin_key = os.getenv("AZURE_SEARCH_ADMIN_KEY", "")
    index_name = os.getenv("AZURE_SEARCH_INDEX", "idx-rag-fase1")
    api_version = os.getenv("AZURE_SEARCH_API_VERSION", "2023-11-01")

    # Dimensión del embedding: tu JSONL trae vectores; para text-embedding-3-small suele ser 1536,
    # y en tu captura se ve 1536. Si cambias modelo, cambia este número.
    embedding_dim = int(os.getenv("AZURE_SEARCH_VECTOR_DIM", "1536"))

    if not endpoint or not admin_key:
        raise RuntimeError("Faltan AZURE_SEARCH_ENDPOINT o AZURE_SEARCH_ADMIN_KEY en el entorno.")

    headers = {"Content-Type": "application/json", "api-key": admin_key}

    # ---------------------------------------------------------------------
    # (Opcional) BORRAR ÍNDICE EXISTENTE para reconstrucción limpia (rebuild)
    # ---------------------------------------------------------------------
    # Actívalo poniendo: $env:AZURE_SEARCH_RECREATE="1"
    recreate = os.getenv("AZURE_SEARCH_RECREATE", "0") == "1"
    index_url = f"{endpoint}/indexes/{index_name}?api-version={api_version}"

    if recreate:
        # Intentamos borrarlo (si no existe, Azure devolverá 404, lo ignoramos)
        del_resp = requests.delete(index_url, headers=headers)
        if del_resp.status_code not in (200, 204, 404):
            raise RuntimeError(f"Error borrando índice: {del_resp.status_code}\n{del_resp.text}")

    # ---------------------------------------------------------------------
    # Definición del índice (schema fijo)
    # ---------------------------------------------------------------------
    # Nota:
    # - "retrievable": se puede devolver en resultados
    # - "filterable": se puede filtrar (ACL, area, etc.)
    # - "searchable": texto full-text (content)
    # - "sortable"/"facetable": no es necesario para este caso
    #
    # Para vectores:
    # - type: Collection(Edm.Single)
    # - dimensions: embedding_dim
    # - vectorSearchProfile: "vs_profile"
    #
    index_schema = {
        "name": index_name,
        "fields": [
            {"name": "id", "type": "Edm.String", "key": True, "filterable": True, "sortable": False, "facetable": False},

            {"name": "content", "type": "Edm.String", "searchable": True, "retrievable": True},

            # Vector field (embedding)
            {"name": "content_vector", "type": "Collection(Edm.Single)", "searchable": True,
             "retrievable": False, "dimensions": embedding_dim, "vectorSearchProfile": "vs_profile"},

            # Metadata / trazabilidad
            {"name": "source_document", "type": "Edm.String", "filterable": True, "retrievable": True},
            {"name": "file_name", "type": "Edm.String", "filterable": True, "retrievable": True},

            {"name": "page", "type": "Edm.Int32", "filterable": True, "retrievable": True},
            {"name": "chunk_id", "type": "Edm.Int32", "filterable": True, "retrievable": True},

            {"name": "area", "type": "Edm.String", "filterable": True, "retrievable": True},

            # ACL
            {"name": "allowed_groups", "type": "Collection(Edm.String)", "filterable": True, "retrievable": True},
        ],

        # Vector search configuration
        "vectorSearch": {
            "algorithms": [
                {
                    "name": "hnsw_algo",
                    "kind": "hnsw",
                    "hnswParameters": {
                        "m": 4,
                        "efConstruction": 200,
                        "efSearch": 100,
                        "metric": "cosine"
                    }
                }
            ],
            "profiles": [
                {"name": "vs_profile", "algorithm": "hnsw_algo"}
            ]
        }
    }

    # Crear índice
    resp = requests.put(index_url, headers=headers, data=json.dumps(index_schema))
    if resp.status_code not in (200, 201):
        raise RuntimeError(f"Error creando índice: {resp.status_code}\n{resp.text}")

    print(f"[OK] Índice creado/actualizado: {index_name}")


if __name__ == "__main__":
    main()
