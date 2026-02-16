from __future__ import annotations

from typing import List
import time
from openai import OpenAI

def embed_texts_openai(
    client: OpenAI,
    model: str,
    #texts: List[str], <----------------Cambiado hoy lunes 09/02/26
    texts: List[float],
    max_retries: int = 6,
    base_sleep: float = 1.0,
) -> List[List[float]]:
    """
    Genera embeddings usando OpenAI.
    Incluye retry exponencial simple.
    """
    if not texts:
        return []

    for attempt in range(max_retries):
        try:
            resp = client.embeddings.create(
                model=model,
                input=texts,
            )
            # resp.data es una lista en el mismo orden que input
            return [item.embedding for item in resp.data]

        except Exception as e:
            # Espera exponencial
            sleep_s = base_sleep * (2 ** attempt)
            if attempt == max_retries - 1:
                raise
            time.sleep(sleep_s)

    # No debería llegar aquí
    raise RuntimeError("Failed to embed texts after retries.")
