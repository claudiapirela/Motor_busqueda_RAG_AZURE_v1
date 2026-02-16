# from __future__ import annotations
# from typing import List, Dict

# def build_rag_prompt(question: str, chunks: List[Dict], max_chunks: int = 8) -> str:
#     """
#     Construye un prompt estilo RAG:
#     - Inyecta evidencia (chunks) con cita: [doc_id | page | rel_path]
#     - Obliga a responder con referencias.
#     """
#     selected = chunks[:max_chunks]

#     context_blocks = []
#     for i, c in enumerate(selected, start=1):
#         rel_path = c.get("rel_path", "")
#         doc_id = c.get("doc_id", "")
#         page = c.get("page", "")
#         snippet = (c.get("text_snippet") or "").strip()

#         context_blocks.append(
#             f"[{i}] SOURCE: {rel_path} | doc_id={doc_id} | page={page}\n"
#             f"TEXT:\n{snippet}\n"
#         )

#     context = "\n---\n".join(context_blocks)

#     prompt = f"""
# Eres un asistente corporativo para manuales y procedimientos.
# Responde en español, claro y accionable.

# REGLAS:
# 1) Usa SOLO la evidencia del CONTEXTO. Si falta info, dilo explícitamente.
# 2) Siempre incluye referencias en el formato: (Fuente: <rel_path>, pág. <page>).
# 3) Si hay varios documentos, agrupa por documento cuando sea útil.
# 4) No inventes pasos que no aparezcan en el contexto.

# PREGUNTA:
# {question}

# CONTEXTO (chunks recuperados):
# {context}

# SALIDA ESPERADA:
# - Respuesta en bullets o pasos numerados (si aplica).
# - Al final: "Referencias" con 3-8 citas.
# """
#     return prompt.strip()

# src/local_rag/prompting.py
# src/local_rag/prompting.py ( Se agregó nuevas reglas - 02/02/26)
# ( Se agregó nueva regla ):
# Regla explícita: no inventar referencias fuera del CONTEXTO
# Citas: etiqueta “pág. PDF” para evitar confusión con numeración impresa
# src/local_rag/prompting.py
from __future__ import annotations

from pathlib import Path
from typing import List, Dict, Any


def _get_chunk_text(chunk: Dict[str, Any], max_chars: int = 1600) -> str:
    """
    Lee el texto del chunk con prioridad:
    1) text_store_path: archivo TXT con el texto completo del chunk (si existe)
    2) text_snippet / snippet / text: fallback si no hay archivo o falla lectura

    Luego normaliza espacios y recorta para no inflar el prompt.
    """
    text = ""

    # 1) Intentar leer texto completo desde archivo en disco (chunk_store)
    p = chunk.get("text_store_path")
    if p:
        try:
            text = Path(p).read_text(encoding="utf-8", errors="ignore")
        except Exception:
            text = ""

    # 2) Fallbacks típicos (si no hay path a archivo)
    if not text:
        text = chunk.get("text_snippet") or chunk.get("snippet") or chunk.get("text") or ""

    # Normaliza y recorta
    text = " ".join(text.split())
    if len(text) > max_chars:
        text = text[:max_chars] + "…"
    return text


def build_rag_prompt(
    question: str,
    chunks: List[Dict[str, Any]],
    max_chunks: int = 8,
) -> str:
    """
    Construye un prompt RAG robusto:
    - Obliga a usar SOLO evidencia del CONTEXTO
    - Obliga a citar SOLO documentos listados en el CONTEXTO (evita 'citas fantasma')
    - Fuerza numeración consecutiva (evita saltos 3->6)
    - Aclara que la página citada es la del visor PDF ("pág. PDF")
    """
    header = (
        "Eres un asistente corporativo para manuales y procedimientos.\n"
        "Responde en español, claro y accionable.\n\n"
        "REGLAS:\n"
        "1) Usa SOLO la evidencia del CONTEXTO. Si falta info, dilo explícitamente.\n"
        "2) Cita SIEMPRE con el formato: (Fuente: <rel_path>, pág. PDF <page>).\n"
        "3) NO inventes pasos que no aparezcan en el contexto.\n"
        "4) NO inventes documentos, rutas ni páginas. En 'Referencias' SOLO puedes citar fuentes del CONTEXTO.\n"
        "5) Si enumeras pasos, numéralos consecutivamente desde 1 sin saltos (1, 2, 3...).\n"
        "\n"
        "SALIDA ESPERADA:\n"
        "- Entrega pasos en lista numerada o viñetas.\n"
        "- Incluye una sección final 'Referencias' (será añadida automáticamente).\n"
    )

    lines = [header, f"\nPREGUNTA:\n{question}\n", "\nCONTEXTO (chunks recuperados):\n"]

    for i, ch in enumerate(chunks[:max_chunks], start=1):
        rel_path = ch.get("rel_path") or ch.get("source_path") or "N/A"
        page = ch.get("page")
        score = ch.get("score")

        chunk_text = _get_chunk_text(ch)

        lines.append(
            f"[{i}] SOURCE: {rel_path} | page={page} | score={score}\n"
            f"TEXT: {chunk_text}\n"
        )

    return "\n".join(lines)
