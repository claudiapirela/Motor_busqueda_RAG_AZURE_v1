"""
04_query.py

Ejecuta consultas contra Azure AI Search:
- Búsqueda híbrida (texto) o vector (opcional si agregas embedding de la query)
- FILTRO por allowed_groups (simula seguridad LDAP)

Requiere:
- AZURE_SEARCH_ENDPOINT
- AZURE_SEARCH_QUERY_KEY   (puede ser query key, NO necesita admin)
- AZURE_SEARCH_INDEX

Ejemplo:
python .\src\azure_search\04_query.py "¿Cómo solicito EPIs?" "G_SST"
"""
from embeddings import embed_texts_openai  # o el nombre real de tu función

from __future__ import annotations

import os
import sys
import json
import requests




def main() -> None:
    if len(sys.argv) < 3:
        print("Uso: python 04_query.py \"<query>\" \"<grupo>\"")
        sys.exit(1)

    query_text = sys.argv[1]
    user_group = sys.argv[2]  # ejemplo "G_SST"

    # Armar el payload, genera el vector del query   <----------------- 09/02/2026
    query_vector = embed_texts_openai(query_text)

    endpoint = os.getenv("AZURE_SEARCH_ENDPOINT", "").rstrip("/")
    query_key = os.getenv("AZURE_SEARCH_QUERY_KEY", "")
    index_name = os.getenv("AZURE_SEARCH_INDEX", "cie-manuales-v1")
    api_version = os.getenv("AZURE_SEARCH_API_VERSION", "2023-11-01")

    if not endpoint or not query_key:
        raise RuntimeError("Faltan AZURE_SEARCH_ENDPOINT o AZURE_SEARCH_QUERY_KEY.")

    # Endpoint de búsqueda
    url = f"{endpoint}/indexes/{index_name}/docs/search?api-version={api_version}"
    headers = {"Content-Type": "application/json", "api-key": query_key}

    # Filtro de seguridad: allowed_groups/any(g: g eq 'G_SST')
    # Puedes construirlo con múltiples grupos del usuario si los tienes.
    security_filter = f"allowed_groups/any(g: g eq '{user_group}')"

    # Búsqueda textual (simple)                    <------------------- 09/02/2026
    # payload = {
    #     "search": query_text,
    #     "filter": security_filter,
    #     "top": 5,
    #     "select": "id,doc_id,area,rel_path,page,section,allowed_groups,content",
    # }
    # 2do cambio
    # payload = {
    # "search": query_text,
    # "top": 5,
    # "select": "id,doc_id,area,rel_path,page,section,allowed_groups,content",
    # }
    # 3er cambio
    payload = {
    "vectorQueries": [
        {
            "kind": "vector",
            "vector": query_vector,
            "fields": "contentVector",
            "k": 5
        }
    ],
    "filter": security_filter,
    "select": "id,doc_id,area,rel_path,page,section,allowed_groups,content",
}


    resp = requests.post(url, headers=headers, data=json.dumps(payload))
    if resp.status_code != 200:
        raise RuntimeError(f"Error query: {resp.status_code}\n{resp.text}")

    data = resp.json()
    results = data.get("value", [])
    print(f"\n[OK] Resultados: {len(results)}\n")
    for r in results:
        print("----")
        print(f"area={r.get('area')} | doc={r.get('rel_path')} | page={r.get('page')} | section={r.get('section')}")
        snippet = (r.get("content") or "")[:300].replace("\n", " ")
        print(f"snippet: {snippet}...")


if __name__ == "__main__":
    main()
