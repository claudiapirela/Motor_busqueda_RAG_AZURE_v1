"""
05_rag_answer.py

RAG mínimo sobre Azure AI Search:
1) Recupera TopK chunks filtrando por allowed_groups
2) Construye prompt con contexto
3) Llama a OpenAI Chat Completions para respuesta natural
4) Imprime respuesta + fuentes

Uso:
python .\src\azure_search\05_rag_answer.py "¿Cómo solicito EPIs?" "G_GENERAL"

Notas:
- OPENAI_API_KEY debe estar en variables de entorno (NO en frontend).
- Este script NO requiere embeddings. Usa búsqueda textual filtrada (estable para empezar).
"""

# src/azure_search/05_rag_answer.py
from __future__ import annotations

import os
import json
import sys
from typing import Any, Dict, List, Optional, Tuple
import requests

from openai import OpenAI


# -----------------------------
# Utilidades
# -----------------------------
def _build_security_filter(user_groups: List[str]) -> str:
    """
    Construye un filtro OData para allowed_groups, tipo:
      allowed_groups/any(g: g eq 'G_GENERAL') or allowed_groups/any(g: g eq 'G_SST')
    """
    groups = [g.strip() for g in (user_groups or []) if str(g).strip()]
    if not groups:
        # Si no hay grupos, que no vea nada (fail closed)
        return "false"

    parts = [f"allowed_groups/any(g: g eq '{g}')" for g in groups]
    return " or ".join(parts)


def _build_area_filter(area: Optional[str]) -> Optional[str]:
    """
    Si usas el campo 'area' en tu índice, puedes filtrar:
      area eq 'OneDrive'
    """
    if not area:
        return None
    a = area.strip()
    if not a:
        return None
    return f"area eq '{a}'"


def _join_filters(*filters: Optional[str]) -> Optional[str]:
    fs = [f for f in filters if f and f.strip()]
    if not fs:
        return None
    if len(fs) == 1:
        return fs[0]
    return " and ".join(f"({f})" for f in fs)


def _embed_query_openai(query: str) -> List[float]:
    """
    Embedding del query para vector search.
    """
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Falta OPENAI_API_KEY para generar embeddings del query.")

    model = os.getenv("OPENAI_EMBED_MODEL", "text-embedding-3-small")
    client = OpenAI(api_key=api_key)

    resp = client.embeddings.create(model=model, input=query)
    return list(resp.data[0].embedding)


# -----------------------------
# Retriever (Azure AI Search)
# -----------------------------
def search_chunks_azure(
    query_text: str,
    user_groups: List[str],
    area: Optional[str],
    topk: int = 8,
    use_vector: bool = False,
    debug: bool = False,
) -> List[Dict[str, Any]]:
    """
    Retorna lista de hits (chunks) desde Azure AI Search.
    Cada hit incluye: content, rel_path, page, section, allowed_groups, score (si viene)
    """
    endpoint = os.getenv("AZURE_SEARCH_ENDPOINT", "").rstrip("/")
    query_key = os.getenv("AZURE_SEARCH_QUERY_KEY", "")
    index_name = os.getenv("AZURE_SEARCH_INDEX", "")
    api_version = os.getenv("AZURE_SEARCH_API_VERSION", "2023-11-01")

    if not endpoint or not query_key or not index_name:
        raise RuntimeError("Faltan AZURE_SEARCH_ENDPOINT / AZURE_SEARCH_QUERY_KEY / AZURE_SEARCH_INDEX.")

    url = f"{endpoint}/indexes/{index_name}/docs/search?api-version={api_version}"
    headers = {"Content-Type": "application/json", "api-key": query_key}

    security_filter = _build_security_filter(user_groups)
    area_filter = _build_area_filter(area)
    final_filter = _join_filters(security_filter, area_filter)

    payload: Dict[str, Any] = {
        "search": query_text if not use_vector else "*",  # en vector puro, search puede ser "*"
        "top": int(topk),
        # OJO: NO incluyas @search.score aquí
        "select": "id,doc_id,area,rel_path,page,section,allowed_groups,content",
    }

    if final_filter:
        payload["filter"] = final_filter

    if use_vector:
        qvec = _embed_query_openai(query_text)
        payload["vectorQueries"] = [
            {
                "kind": "vector",
                "vector": qvec,
                "fields": "contentVector",
                "k": int(topk),
            }
        ]

    if debug:
        print("\n[DEBUG] Azure Search payload:\n", json.dumps(payload, ensure_ascii=False, indent=2))

    resp = requests.post(url, headers=headers, data=json.dumps(payload))
    if resp.status_code != 200:
        raise RuntimeError(f"Error query Azure Search: {resp.status_code}\n{resp.text}")

    data = resp.json()
    return data.get("value", [])


# -----------------------------
# Prompt + LLM
# -----------------------------
def _build_context(hits: List[Dict[str, Any]], max_chars: int = 8000) -> Tuple[str, List[Dict[str, Any]]]:
    """
    Construye el contexto para el LLM y referencias.
    """
    refs: List[Dict[str, Any]] = []
    parts: List[str] = []
    total = 0

    for h in hits:
        rel = h.get("rel_path") or ""
        page = h.get("page")
        content = h.get("content") or ""
        score = h.get("@search.score", None)

        snippet = content.strip()
        blob = f"[DOC: {rel} | page: {page} | score: {score}]\n{snippet}\n"

        if total + len(blob) > max_chars:
            blob = blob[: max(0, max_chars - total)]
        if not blob.strip():
            continue

        parts.append(blob)
        total += len(blob)

        refs.append(
            {
                "rel_path": rel,
                "page": page,
                "section": h.get("section"),
                "area": h.get("area"),
                "score": score,
            }
        )

        if total >= max_chars:
            break

    return "\n".join(parts), refs


def answer_rag_azure(
    query: str,
    user_groups: List[str],
    area: Optional[str] = None,
    topk: int = 8,
    min_score: Optional[float] = None,
    top_docs: int = 3,   # ✅ AGREGAR ESTO 10/02/2026
    debug: bool = False,
) -> Dict[str, Any]:
    """
    RAG completo: retrieve (Azure Search) + generate (LLM).
    """
    use_vector = os.getenv("AZURE_SEARCH_USE_VECTOR", "0").strip() == "1"

    hits = search_chunks_azure(
        query_text=query,
        user_groups=user_groups,
        area=area,
        topk=topk,
        use_vector=use_vector,
        debug=debug,
    )
    hits_for_llm = hits[:top_docs] #<============ agreegado el 10/02/26 a las 2:32 

    # Filtro opcional por score (si quieres)
    if min_score is not None:
        filtered = []
        for h in hits:
            sc = h.get("@search.score")
            if sc is None:
                # Si no viene score, lo dejamos pasar (o puedes descartarlo)
                filtered.append(h)
            else:
                if float(sc) >= float(min_score):
                    filtered.append(h)
        hits = filtered

    if not hits:
        return {
            "answer": "No encontré información accesible para tus grupos/área con ese criterio. Prueba reformular o ampliar permisos.",
            "references": [],
        }

    context, refs = _build_context(hits)

    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Falta OPENAI_API_KEY para generar la respuesta natural (LLM).")

    model = os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini")
    client = OpenAI(api_key=api_key)

    system = (
        "Eres un asistente corporativo. Responde SOLO usando el CONTEXTO entregado. "
        "Si el contexto no contiene la respuesta, dilo explícitamente."
    )
    user = f"Pregunta: {query}\n\nCONTEXTO:\n{context}"

    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        temperature=0.2,
    )

    answer = resp.choices[0].message.content.strip()
    return {"answer": answer, "references": refs}


# -----------------------------
# CLI
# -----------------------------
def main() -> None:
    if len(sys.argv) < 3:
        print('Uso: python 05_rag_answer.py "<query>" "<grupo1,grupo2,...>" [area]')
        sys.exit(1)

    query = sys.argv[1]
    groups_csv = sys.argv[2]
    area = sys.argv[3] if len(sys.argv) >= 4 else None

    user_groups = [g.strip() for g in groups_csv.split(",") if g.strip()]

    out = answer_rag_azure(
        query=query,
        user_groups=user_groups,
        area=area,
        topk=8,
        min_score=None,
        debug=False,
    )

    print("\n=== ANSWER ===\n")
    print(out["answer"])
    print("\n=== REFERENCES ===\n")
    for r in out["references"][:8]:
        print(r)


if __name__ == "__main__":
    main()
