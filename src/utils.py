from __future__ import annotations

import hashlib
from pathlib import Path

def file_sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            b = f.read(chunk_size)
            if not b:
                break
            h.update(b)
    return h.hexdigest()

def doc_id_from_relative_path(rel_path_posix: str) -> str:
    """
    Genera un doc_id estable a partir de la ruta relativa.
    Ej:
      rel_path_posix = 'Seguridad/Plan Evacuacion/manual.pdf'
    Evitamos colisiones (dos manual.pdf en distintas áreas).
    """
    raw = rel_path_posix.encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:20]  # corto pero estable

def stable_chunk_id(doc_id: str, page: int, chunk_index: int, content_hash: str) -> str:
    raw = f"{doc_id}|p{page}|c{chunk_index}|{content_hash}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:32]
