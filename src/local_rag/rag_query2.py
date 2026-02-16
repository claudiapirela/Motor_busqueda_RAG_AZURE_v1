# src/local_rag/rag_query.py
from __future__ import annotations

import argparse
import os
from typing import List

from dotenv import load_dotenv
from openai import OpenAI

from src.local_faiss.query import search_faiss
from src.local_rag.prompting import build_rag_prompt


def _parse_groups(groups_raw: str) -> List[str]:
    """
    Admite: "G_A,G_B" o "G_A;G_B" o "G_A"
    """
    if not groups_raw:
        return []
    s = groups_raw.strip()
    # Permite separador ; o ,
    parts = []
    for sep in [",", ";"]:
        if sep in s:
            parts = [p.strip() for p in s.split(sep)]
            break
    if not parts:
        parts = [s]
    return [p for p in parts if p]


def main():
    parser = argparse.ArgumentParser(description="Local RAG (FAISS + ACL) query runner")
    parser.add_argument("-q", "--query", required=True, help="Pregunta del usuario")
    parser.add_argument("--groups", required=True, help="Grupos del usuario (ej: G_GENERAL o G_SST;G_DIRECCION)")
    parser.add_argument("--area", default=None, help='(Opcional) Restringe búsqueda a un área exacta. Ej: "Administración CieP3"')
    parser.add_argument("--topk", type=int, default=8, help="Número de chunks a usar")
    parser.add_argument("--debug", action="store_true", help="Imprime trazas de retrieval/ACL/prompt")
    parser.add_argument("--no-llm", action="store_true", help="Solo retrieval (no llama al modelo). Útil para tests ACL.")

    args = parser.parse_args()

    load_dotenv()
    api_key = os.getenv("OPENAI_API_KEY")
    chat_model = os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini")

    if not api_key and not args.no_llm:
        raise RuntimeError("Falta OPENAI_API_KEY en tu .env (o usa --no-llm para solo retrieval).")

    question = args.query.strip()
    user_groups = _parse_groups(args.groups)

    if args.debug:
        print(f"[DEBUG] args.query        = {question}")
        print(f"[DEBUG] args.groups(raw)  = {args.groups!r}")
        print(f"[DEBUG] user_groups(parsed)= {user_groups}")
        print(f"[DEBUG] area_filter       = {args.area!r}")
        print(f"[DEBUG] topk              = {args.topk}")

    # 1) RETRIEVE (FAISS + ACL + (opcional) área)
    chunks = search_faiss(
        question=question,
        user_groups=user_groups,
        top_k=args.topk,
        area_filter=args.area,
        debug=args.debug,
    )

    if args.debug:
        print(f"[DEBUG] chunks_returned = {len(chunks)} (después de ACL/area)")

    if not chunks:
        print("No se encontraron chunks después del filtro ACL/area.")
        return

    # Si estás testeando ACL/retrieval, no uses LLM:
    if args.no_llm:
        print("\n========== RETRIEVAL ONLY (TOP CHUNKS) ==========\n")
        for i, ch in enumerate(chunks, 1):
            print(f"[{i}] score={ch['score']:.4f} area={ch['area']} page={ch['page']} rel={ch['rel_path']}")
            print(f"    allowed_groups={ch['allowed_groups']}")
            print(f"    text[:250]={ch['text'][:250]}")
            print()
        return

    # 2) BUILD PROMPT
    prompt = build_rag_prompt(question=question, chunks=chunks, max_chunks=args.topk)

    if args.debug:
        print("\n[DEBUG] Prompt preview (primeros 900 chars):\n")
        print(prompt[:900])
        print("\n[DEBUG] --- end prompt preview ---\n")

    # 3) GENERATE (LLM chat)
    client = OpenAI(api_key=api_key)
    resp = client.chat.completions.create(
        model=chat_model,
        messages=[
            {"role": "system", "content": "Eres un asistente corporativo para manuales y procedimientos."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
    )

    answer = resp.choices[0].message.content
    print("\n================= RESPUESTA =================\n")
    print(answer)

    if args.debug:
        print(f"\n[DEBUG] user_groups(raw)    = {args.groups!r}")
        print(f"[DEBUG] user_groups(parsed) = {user_groups}")


if __name__ == "__main__":
    main()
