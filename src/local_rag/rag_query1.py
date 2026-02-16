from __future__ import annotations

import os
from dotenv import load_dotenv
from openai import OpenAI

from src.local_faiss.query import search_faiss
from src.local_rag.prompting import build_rag_prompt

# IMPORTANTE:
# Ajusta este import según cómo tengas implementado tu retrieve en local_faiss.
# La idea es que `search_faiss(question, user_groups, top_k)` devuelva una lista de dicts:
# [{text_snippet, rel_path, doc_id, page, allowed_groups, score, ...}, ...]
from src.local_faiss.query import search_faiss  # <-- si tu query.py no tiene esto, dime y lo adaptamos

def main():
    load_dotenv()

    api_key = os.getenv("OPENAI_API_KEY")
    chat_model = os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini")

    if not api_key:
        raise RuntimeError("Falta OPENAI_API_KEY en tu .env")

    client = OpenAI(api_key=api_key)

    question = "Resume el contenido del Portal del empleado"
    user_groups = ["G_GENERAL"]  # simula los grupos del usuario (LDAP)
    top_k = 8

    # 1) RETRIEVE (FAISS + ACL)
    chunks = search_faiss(question=question, user_groups=user_groups, top_k=top_k)

    if not chunks:
        print("No se encontraron chunks después del filtro ACL.")
        return

    # 2) BUILD PROMPT
    prompt = build_rag_prompt(question=question, chunks=chunks, max_chunks=top_k)

    # 3) GENERATE (LLM chat)
    resp = client.chat.completions.create(
        model=chat_model,
        messages=[
            {"role": "system", "content": "Eres un asistente RAG corporativo."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
    )

    answer = resp.choices[0].message.content
    print("\n================= RESPUESTA =================\n")
    print(answer)
    ## --------- Comprobar ------
    


if __name__ == "__main__":
    main()
