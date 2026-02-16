"""
04_query.py (VERSIÓN ROBUSTA Y DEMO-READY)

Consulta Azure AI Search:
- Vector search (por defecto)
- Filtro por allowed_groups (ACL)
- Filtro opcional por area
- Embedding del query vía OpenAI

Requiere en .env:
- AZURE_SEARCH_ENDPOINT
- AZURE_SEARCH_ADMIN_KEY (o AZURE_SEARCH_QUERY_KEY)
- AZURE_SEARCH_INDEX
- OPENAI_API_KEY
- OPENAI_EMBED_MODEL
Opcional:
- AZURE_SEARCH_USE_VECTOR (1 o 0)
- AZURE_SEARCH_TOPK
"""

from __future__ import annotations
import os
import sys
import json
import requests
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()


# ===============================
# Embedding del query (OpenAI)
# ===============================
def embed_query_openai(text: str) -> list[float]:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    model = os.getenv("OPENAI_EMBED_MODEL", "text-embedding-3-small")

    if not api_key:
        raise RuntimeError("❌ Falta OPENAI_API_KEY en .env")

    try:
        client = OpenAI(api_key=api_key)
        resp = client.embeddings.create(model=model, input=[text])
        return resp.data[0].embedding
    except Exception as e:
        raise RuntimeError(f"❌ Error generando embedding: {str(e)}")


# ===============================
# MAIN
# ===============================
def main() -> None:

    if len(sys.argv) < 3:
        print('Uso: python -m src.azure_search.04_query "<query>" "<grupo>" [area]')
        sys.exit(1)

    query_text = sys.argv[1]
    user_group = sys.argv[2]
    area = sys.argv[3] if len(sys.argv) >= 4 else None

    endpoint = os.getenv("AZURE_SEARCH_ENDPOINT", "").rstrip("/")
    key = (os.getenv("AZURE_SEARCH_QUERY_KEY", "") or
           os.getenv("AZURE_SEARCH_ADMIN_KEY", "")).strip()
    index_name = os.getenv("AZURE_SEARCH_INDEX", "idx-rag-fase1")
    api_version = os.getenv("AZURE_SEARCH_API_VERSION", "2023-11-01")

    if not endpoint:
        raise RuntimeError("❌ Falta AZURE_SEARCH_ENDPOINT en .env")

    if not key:
        raise RuntimeError("❌ Falta AZURE_SEARCH_QUERY_KEY o AZURE_SEARCH_ADMIN_KEY en .env")

    url = f"{endpoint}/indexes/{index_name}/docs/search?api-version={api_version}"
    headers = {"Content-Type": "application/json", "api-key": key}

    # ===============================
    # Filtros de seguridad (ACL)
    # ===============================
    security_filter = f"allowed_groups/any(g: g eq '{user_group}')"
    area_filter = f"area eq '{area}'" if area else None
    final_filter = f"({security_filter}) and ({area_filter})" if area_filter else security_filter

    use_vector = os.getenv("AZURE_SEARCH_USE_VECTOR", "1") == "1"
    top_k = int(os.getenv("AZURE_SEARCH_TOPK", "5"))

    select = "id,area,source_document,file_name,page,chunk_id,allowed_groups,content"

    # ===============================
    # Construcción del payload
    # ===============================
    if use_vector:
        print("🔎 Modo: VECTOR SEARCH")
        qvec = embed_query_openai(query_text)

        payload = {
            "search": "*",
            "vectorQueries": [{
                "kind": "vector",
                "vector": qvec,
                "fields": "content_vector",
                "k": top_k
            }],
            "filter": final_filter,
            "select": select
        }
    else:
        print("🔎 Modo: TEXT SEARCH")
        payload = {
            "search": query_text,
            "top": top_k,
            "filter": final_filter,
            "select": select
        }

    # ===============================
    # Llamada a Azure
    # ===============================
    resp = requests.post(url, headers=headers, data=json.dumps(payload))

    if resp.status_code != 200:
        raise RuntimeError(f"❌ Error en query: {resp.status_code}\n{resp.text}")

    data = resp.json()
    results = data.get("value", [])

    print("\n===================================")
    print(f"✅ Resultados encontrados: {len(results)}")
    print("===================================\n")

    if not results:
        print("⚠️ No se encontraron resultados con los filtros actuales.")
        return

    for i, r in enumerate(results, start=1):
        print(f"RESULTADO #{i}")
        print("-----------------------------------")
        print(f"Área: {r.get('area')}")
        print(f"Documento: {r.get('source_document')}")
        print(f"Página: {r.get('page')} | Chunk: {r.get('chunk_id')}")
        print(f"Grupos permitidos: {r.get('allowed_groups')}")
        snippet = (r.get("content") or "")[:300].replace("\n", " ")
        print(f"Snippet: {snippet} ...")
        print()


if __name__ == "__main__":
    main()
