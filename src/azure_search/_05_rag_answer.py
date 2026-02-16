"""
_05_rag_answer.py (AJUSTADO A TU ÍNDICE idx-rag-fase1)

RAG mínimo sobre Azure AI Search:
1) Recupera TopK chunks filtrando por allowed_groups (+ área opcional)
2) Construye prompt con contexto
3) Llama a OpenAI Chat Completions para respuesta natural
4) Retorna respuesta + referencias (source_document, page, chunk_id) para visor on-prem

Arquitectura Fase 1:
- NO subimos PDFs a Azure.
- El PDF se abre desde on-prem usando source_document (ruta relativa a input_pdfs).

Uso CLI:
python -m src.azure_search._05_rag_answer "¿Cómo solicito EPIs?" "G_GENERAL" "Administración CieP3"

Env:
AZURE_SEARCH_ENDPOINT, AZURE_SEARCH_ADMIN_KEY, AZURE_SEARCH_INDEX
(opcional) AZURE_SEARCH_QUERY_KEY
OPENAI_API_KEY, OPENAI_EMBED_MODEL, OPENAI_CHAT_MODEL
AZURE_SEARCH_USE_VECTOR=1  (si quieres vector search)
"""

from __future__ import annotations

import os
import json
import sys
from typing import Any, Dict, List, Optional, Tuple

import requests
from openai import OpenAI


# -----------------------------
# Filtros de seguridad / área
# -----------------------------
def _build_security_filter(user_groups: List[str]) -> str:
    """
    allowed_groups/any(g: g eq 'G_GENERAL') or allowed_groups/any(g: g eq 'G_SST')
    Fail-closed: si no hay grupos, no devuelve nada.
    """
    groups = [g.strip() for g in (user_groups or []) if str(g).strip()]
    if not groups:
        return "false"
    return " or ".join([f"allowed_groups/any(g: g eq '{g}')" for g in groups])


def _build_area_filter(area: Optional[str]) -> Optional[str]:
    if not area:
        return None
    a = area.strip()
    return f"area eq '{a}'" if a else None


def _join_filters(*filters: Optional[str]) -> Optional[str]:
    fs = [f for f in filters if f and f.strip()]
    if not fs:
        return None
    if len(fs) == 1:
        return fs[0]
    return " and ".join(f"({f})" for f in fs)


# -----------------------------
# Embeddings de query (vector)
# -----------------------------
def _embed_query_openai(query: str) -> List[float]:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Falta OPENAI_API_KEY para generar embeddings del query.")

    model = os.getenv("OPENAI_EMBED_MODEL", "text-embedding-3-small").strip()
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
    Retorna lista de hits desde Azure AI Search con schema del índice:
      id, area, source_document, file_name, page, chunk_id, allowed_groups, content, @search.score
    """
    endpoint = os.getenv("AZURE_SEARCH_ENDPOINT", "").rstrip("/")
    index_name = os.getenv("AZURE_SEARCH_INDEX", "").strip()
    api_version = os.getenv("AZURE_SEARCH_API_VERSION", "2023-11-01").strip()

    # Key: preferimos Query Key si existe, si no, usamos Admin Key (para arrancar)
    query_key = os.getenv("AZURE_SEARCH_QUERY_KEY", "").strip()
    admin_key = os.getenv("AZURE_SEARCH_ADMIN_KEY", "").strip()
    key = query_key or admin_key

    if not endpoint or not index_name or not key:
        raise RuntimeError(
            "Faltan AZURE_SEARCH_ENDPOINT / AZURE_SEARCH_INDEX / (AZURE_SEARCH_QUERY_KEY o AZURE_SEARCH_ADMIN_KEY)."
        )

    url = f"{endpoint}/indexes/{index_name}/docs/search?api-version={api_version}"
    headers = {"Content-Type": "application/json", "api-key": key}

    security_filter = _build_security_filter(user_groups)
    area_filter = _build_area_filter(area)
    final_filter = _join_filters(security_filter, area_filter)

    # Campos EXACTOS del índice en Azure
    select = "id,area,source_document,file_name,page,chunk_id,allowed_groups,content"

    # payload: Dict[str, Any] = {
    #     "search": "*" if use_vector else query_text,
    #     "top": int(topk),
    #     "select": select,
    # }
    payload: Dict[str, Any] = {
        # HÍBRIDO: mantenemos search textual incluso cuando hay vector
        "search": query_text,
        "top": int(topk),
        "select": select,
    }



    if final_filter:
        payload["filter"] = final_filter

    # Vector search usando tu campo content_vector
    if use_vector:
        qvec = _embed_query_openai(query_text)
        payload["vectorQueries"] = [
            {
                "kind": "vector",
                "vector": qvec,
                "fields": "content_vector",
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
# Contexto + referencias
# -----------------------------
def _build_context(hits: List[Dict[str, Any]], max_chars: int = 8000) -> Tuple[str, List[Dict[str, Any]]]:
    """
    Construye contexto para LLM y referencias para el frontend.
    """
    refs: List[Dict[str, Any]] = []
    parts: List[str] = []
    total = 0

    for h in hits:
        src = h.get("source_document") or ""
        page = h.get("page")
        chunk_id = h.get("chunk_id")
        area = h.get("area")
        content = (h.get("content") or "").strip()
        score = h.get("@search.score")

        if not content:
            continue

        block = f"[DOC: {src} | page: {page} | chunk: {chunk_id} | area: {area} | score: {score}]\n{content}\n"
        if total + len(block) > max_chars:
            block = block[: max(0, max_chars - total)]
        if not block.strip():
            continue

        parts.append(block)
        total += len(block)

        refs.append(
            {
                "source_document": src,
                "file_name": h.get("file_name"),
                "page": page,
                "chunk_id": chunk_id,
                "area": area,
                "score": score,
            }
        )

        if total >= max_chars:
            break

    return "\n".join(parts), refs

##### ==================
# RERANKER reranker LLM  <============= 12/02/2026
#### ==================0

def _rerank_hits_llm(
    query: str,
    hits: List[Dict[str, Any]],
    top_n: int,
    debug: bool = False,
) -> List[Dict[str, Any]]:
    """
    Reranking premium con LLM (barato) para mejorar relevancia.
    - No genera respuesta.
    - Solo reordena / selecciona top_n.
    """
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        # Sin key, no podemos rerankear; devolvemos hits tal cual
        return hits[:top_n]

    # Modelo barato y rápido para ranking (puedes cambiarlo en .env)
    model = os.getenv("OPENAI_RERANK_MODEL", os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini")).strip()

    # Armamos una lista compacta de candidatos (texto acotado)
    candidates = []
    for i, h in enumerate(hits, start=1):
        content = (h.get("content") or "").strip().replace("\n", " ")
        content = content[:600]  # límite para costo/latencia
        candidates.append(
            {
                "i": i,
                "source_document": h.get("source_document"),
                "page": h.get("page"),
                "chunk_id": h.get("chunk_id"),
                "area": h.get("area"),
                "score": h.get("@search.score"),
                "text": content,
            }
        )

    client = OpenAI(api_key=api_key)

    system = (
        "Eres un reranker. Tu tarea es seleccionar los fragmentos MÁS relevantes para responder la pregunta. "
        "Devuelve SOLO un JSON válido con esta forma: {\"selected\": [<indices>]}. "
        "Los indices son números de la lista de candidatos (campo i). "
        "Reglas: prioriza coincidencia de intención y términos específicos; penaliza coincidencias genéricas."
    )

    user = {
        "query": query,
        "top_n": int(top_n),
        "candidates": candidates,
    }

    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(user, ensure_ascii=False)},
        ],
        temperature=0.0,
    )

    raw = resp.choices[0].message.content.strip()

    if debug:
        print("\n[DEBUG] RERANK raw:\n", raw)

    try:
        obj = json.loads(raw)
        selected = obj.get("selected", [])
        # Normalizamos: keep only valid indices
        selected_set = [int(x) for x in selected if isinstance(x, (int, float, str)) and str(x).isdigit()]
        selected_set = [x for x in selected_set if 1 <= x <= len(hits)]
        # Si el modelo devolvió pocos, completamos con orden original
        if not selected_set:
            return hits[:top_n]
        # Reordenamos según selected
        reranked = [hits[i - 1] for i in selected_set]
        # Completar si faltan
        if len(reranked) < top_n:
            for h in hits:
                if h not in reranked:
                    reranked.append(h)
                if len(reranked) >= top_n:
                    break
        return reranked[:top_n]
    except Exception:
        # Si el LLM devolvió algo no parseable, no rompemos el flujo
        return hits[:top_n]



# -----------------------------
# RAG end-to-end
# -----------------------------
def answer_rag_azure(
    query: str,
    user_groups: List[str],
    area: Optional[str] = None,
    topk: int = 8,
    min_score: Optional[float] = None,
    top_docs: int = 3,
    debug: bool = False,
) -> Dict[str, Any]:
    """
    Retrieve (Azure Search) + Generate (OpenAI).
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

    # Score filter opcional
    if min_score is not None:
        filtered = []
        for h in hits:
            sc = h.get("@search.score")
            if sc is None or float(sc) >= float(min_score):
                filtered.append(h)
        hits = filtered

    if not hits:
        return {
            "answer": "No encontré información accesible para tus grupos/área con ese criterio. Prueba reformular o ampliar permisos.",
            "references": [],
        }

    # hits_for_llm = hits[: max(1, int(top_docs))]
    # context, refs = _build_context(hits_for_llm)

    # 1) Tomamos un pool más grande para rerank (ej: 20 o topk)
    pool_n = min(len(hits), max(10, int(topk)))
    pool = hits[:pool_n]

    # 2) Rerank premium (LLM) para quedarnos con top_docs realmente relevantes
    top_docs_n = max(1, int(top_docs))
    reranked = _rerank_hits_llm(query=query, hits=pool, top_n=top_docs_n, debug=debug)

    context, refs = _build_context(reranked)


    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Falta OPENAI_API_KEY para generar la respuesta (LLM).")

    model = os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini").strip()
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
        print('Uso: python -m src.azure_search._05_rag_answer "<query>" "<grupo1,grupo2,...>" [area]')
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
        top_docs=3,
        debug=False,
    )

    print("\n=== ANSWER ===\n")
    print(out["answer"])
    print("\n=== REFERENCES ===\n")
    for r in out["references"]:
        print(r)


if __name__ == "__main__":
    main()
