"""
Local query against FAISS index + security filtering (ACL).

Simula Azure AI Search (vector search + security trimming):
  - Vector search (FAISS) para candidatos
  - Filtro por allowed_groups (ACL)
  - Retorna chunks listos para RAG (incluye text_store_path y texto)

Uso:
  python -m src.local_faiss.query -q "¿Cómo solicito vacaciones?" --groups G_GENERAL --debug
  python -m src.local_faiss.query -q "Cómo añadir un firmante" --groups G_SST --debug
"""

# src/local_faiss/query.py
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import faiss
from dotenv import load_dotenv
from openai import OpenAI

# =========================
# Config de artefactos
# =========================
INDEX_PATH = Path("output/faiss/index.faiss")
META_PATH = Path("output/faiss/meta.parquet")

# Lee variables desde .env
load_dotenv()
EMBED_MODEL = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
API_KEY = os.getenv("OPENAI_API_KEY")


# =========================
# Helpers
# =========================
def _parse_groups(groups_raw: str) -> List[str]:
    """
    Admite formatos:
      - "G_A,G_B"
      - "G_A;G_B"
      - "G_A"
      - "['G_A','G_B']" (si alguien pega lista)
    """
    if not groups_raw:
        return []

    s = groups_raw.strip()

    # Si viene como lista tipo "['G_A','G_B']"
    if s.startswith("[") and s.endswith("]"):
        s = s.strip("[]")
        parts = re.split(r"[;,]", s)
        out = []
        for p in parts:
            p = p.strip().strip("'").strip('"')
            if p:
                out.append(p)
        return out

    # Separadores estándar
    parts = re.split(r"[;,]", s)
    return [p.strip() for p in parts if p.strip()]


def _ensure_set(x: Any) -> Set[str]:
    """
    Convierte allowed_groups guardado en parquet a set[str].
    Puede venir como:
      - list
      - numpy array
      - string "G_A;G_B"
      - None
    """
    if x is None:
        return set()

    # Si ya viene como lista/array
    if isinstance(x, (list, tuple, set)):
        return {str(v).strip() for v in x if str(v).strip()}

    # Si viene como numpy array / pandas array
    try:
        import numpy as _np

        if isinstance(x, _np.ndarray):
            return {str(v).strip() for v in x.tolist() if str(v).strip()}
    except Exception:
        pass

    # Si viene como string
    if isinstance(x, str):
        return set(_parse_groups(x))

    # Fallback
    return {str(x).strip()} if str(x).strip() else set()


def _load_chunk_text(row: Dict[str, Any], max_chars: int = 900) -> str:
    """
    Prioridad:
    1) text_store_path (lee .txt completo)
    2) text_snippet / snippet / text
    """
    p = row.get("text_store_path")
    text = ""

    if p:
        try:
            text = Path(p).read_text(encoding="utf-8", errors="ignore")
        except Exception:
            text = ""

    if not text:
        text = row.get("text_snippet") or row.get("snippet") or row.get("text") or ""

    # Limpieza + recorte para prompt/debug
    text = " ".join(text.split())
    if len(text) > max_chars:
        text = text[:max_chars] + "..."
    return text


def _embed_query_openai(question: str) -> np.ndarray:
    """
    Embedding del query usando OpenAI. Devuelve vector np.float32 shape (dim,)
    """
    if not API_KEY:
        raise RuntimeError("Falta OPENAI_API_KEY en tu .env")

    client = OpenAI(api_key=API_KEY)
    resp = client.embeddings.create(model=EMBED_MODEL, input=question)
    vec = np.array(resp.data[0].embedding, dtype="float32")
    return vec


# =========================
# Core: search_faiss
# =========================
def search_faiss(
    question: str,
    user_groups: List[str],
    top_k: int = 8,
    area_filter: Optional[str] = None,
    debug: bool = False,
) -> List[Dict[str, Any]]:
    """
    1) Carga FAISS index + metadata
    2) Busca top_k*X candidatos
    3) Aplica filtro ACL (allowed_groups intersect user_groups)
    4) (Opcional) Filtro por área (carpeta) para tests deterministas
    5) Devuelve hits listos para RAG

    NOTA: top_k final es DESPUÉS de filtrar.
    """
    if not INDEX_PATH.exists() or not META_PATH.exists():
        raise FileNotFoundError("Missing FAISS artifacts. Run build_index first.")

    # Cargar índice y metadata
    index = faiss.read_index(str(INDEX_PATH))
    meta = pd.read_parquet(META_PATH)

    # Embed query
    qvec = _embed_query_openai(question).reshape(1, -1)

    # Pedimos más candidatos para que el filtro ACL no nos deje en 0
    k_candidates = min(len(meta), max(top_k * 8, 30))
    scores, ids = index.search(qvec, k_candidates)

    user_groups_set = set(user_groups or [])
    hits: List[Dict[str, Any]] = []

    for score, idx in zip(scores[0].tolist(), ids[0].tolist()):
        if idx < 0:
            continue

        row = meta.iloc[idx].to_dict()

        # Normaliza allowed_groups
        allowed = _ensure_set(row.get("allowed_groups"))

        # Filtro ACL
        if allowed and user_groups_set and allowed.isdisjoint(user_groups_set):
            continue

        # Filtro por área (si lo pedimos)
        if area_filter:
            if str(row.get("area", "")).strip() != area_filter.strip():
                continue

        # Construye hit
        hit = {
            "score": float(score),
            "chunk_id": row.get("chunk_id"),
            "doc_id": row.get("doc_id"),
            "area": row.get("area"),
            "rel_path": row.get("rel_path"),
            "source_path": row.get("source_path"),
            "page": int(row.get("page") or 0),
            "section": row.get("section"),
            "allowed_groups": sorted(list(allowed)) if allowed else [],
            "text_store_path": row.get("text_store_path"),
            # Esto es clave: el texto real para el prompt
            "text": _load_chunk_text(row),
        }

        hits.append(hit)

        if debug:
            print(
                f"[DEBUG] hit score={hit['score']:.4f} area={hit['area']} page={hit['page']} "
                f"rel_path={hit['rel_path']} allowed={hit['allowed_groups']}"
            )

        if len(hits) >= top_k:
            break

    return hits
