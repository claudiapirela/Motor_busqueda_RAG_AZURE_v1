from __future__ import annotations

from dataclasses import dataclass
from typing import List
import tiktoken

@dataclass
class Chunk:
    chunk_index: int
    text: str

def chunk_text_by_tokens(text: str, chunk_tokens: int, overlap: int, encoding_name: str = "cl100k_base") -> List[Chunk]:
    """
    Divide texto en chunks por tokens usando tiktoken.
    Preserva orden. Overlap para mejorar continuidad.
    """
    if not text:
        return []

    enc = tiktoken.get_encoding(encoding_name)
    tokens = enc.encode(text)

    chunks: List[Chunk] = []
    start = 0
    idx = 0

    while start < len(tokens):
        end = min(start + chunk_tokens, len(tokens))
        chunk_tok = tokens[start:end]
        chunk_txt = enc.decode(chunk_tok).strip()
        if chunk_txt:
            chunks.append(Chunk(chunk_index=idx, text=chunk_txt))
            idx += 1

        if end == len(tokens):
            break

        # Avanza con solape
        start = max(0, end - overlap)

    return chunks
