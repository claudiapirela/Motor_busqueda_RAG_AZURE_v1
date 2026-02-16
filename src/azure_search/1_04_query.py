"""
04_query.py (AJUSTADO)
Consulta Azure AI Search:
- Texto o Vector + filtro allowed_groups
- Filtro opcional por area

Requiere:
- AZURE_SEARCH_ENDPOINT
- AZURE_SEARCH_ADMIN_KEY (o AZURE_SEARCH_QUERY_KEY)
- AZURE_SEARCH_INDEX
- OPENAI_API_KEY + OPENAI_EMBED_MODEL para vector
"""

from __future__ import annotations
import os, sys, json, requests

from dotenv import load_dotenv
load_dotenv()

from openai import OpenAI


def embed_query_openai(text: str) -> list[float]:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    model = os.getenv("OPENAI_EMBED_MODEL", "text-embedding-3-small")
    if not api_key:
        raise RuntimeError("Falta OPENAI_API_KEY para embeddings del query.")
    client = OpenAI(api_key=api_key)
    resp = client.embeddings.create(model=model, input=[text])
    return resp.data[0].embedding


def main() -> None:
    if len(sys.argv) < 3:
        print('Uso: python 04_query.py "<query>" "<grupo>" [area]')
        sys.exit(1)

    query_text = sys.argv[1]
    user_group = sys.argv[2]
    area = sys.argv[3] if len(sys.argv) >= 4 else None

    endpoint = os.getenv("AZURE_SEARCH_ENDPOINT", "").rstrip("/")
    # Para simplificar, usa ADMIN_KEY también en query (luego creamos Query Key)
    key = (os.getenv("AZURE_SEARCH_QUERY_KEY", "") or os.getenv("AZURE_SEARCH_ADMIN_KEY", "")).strip()
    index_name = os.getenv("AZURE_SEARCH_INDEX", "idx-rag-fase1")
    api_version = os.getenv("AZURE_SEARCH_API_VERSION", "2023-11-01")

    if not endpoint or not key:
        raise RuntimeError("Faltan AZURE_SEARCH_ENDPOINT y (AZURE_SEARCH_QUERY_KEY o AZURE_SEARCH_ADMIN_KEY).")

    url = f"{endpoint}/indexes/{index_name}/docs/search?api-version={api_version}"
    headers = {"Content-Type": "application/json", "api-key": key}

    # Filtro seguridad + área
    security_filter = f"allowed_groups/any(g: g eq '{user_group}')"
    area_filter = f"area eq '{area}'" if area else None
    final_filter = f"({security_filter}) and ({area_filter})" if area_filter else security_filter

    use_vector = os.getenv("AZURE_SEARCH_USE_VECTOR", "1") == "1"

    select = "id,area,source_document,file_name,page,chunk_id,allowed_groups,content"

    if use_vector:
        qvec = embed_query_openai(query_text)
        payload = {
            "search": "*",
            "vectorQueries": [{
                "kind": "vector",
                "vector": qvec,
                "fields": "content_vector",
                "k": 5
            }],
            "filter": final_filter,
            "select": select
        }
    else:
        payload = {
            "search": query_text,
            "top": 5,
            "filter": final_filter,
            "select": select
        }

    resp = requests.post(url, headers=headers, data=json.dumps(payload))
    if resp.status_code != 200:
        raise RuntimeError(f"Error query: {resp.status_code}\n{resp.text}")

    data = resp.json()
    results = data.get("value", [])
    print(f"\n[OK] Resultados: {len(results)}\n")

    for r in results:
        print("----")
        print(f"area={r.get('area')} | doc={r.get('source_document')} | page={r.get('page')} | chunk={r.get('chunk_id')}")
        snippet = (r.get("content") or "")[:250].replace("\n", " ")
        print(f"snippet: {snippet} ...")


if __name__ == "__main__":
    main()
