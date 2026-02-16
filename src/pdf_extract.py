from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List
import fitz  # PyMuPDF

@dataclass
class PageText:
    page: int
    text: str

def extract_pdf_text_by_page(pdf_path: Path) -> List[PageText]:
    """
    MVP extractor:
    - Extrae texto por página desde PDFs con texto embebido.
    - Si el PDF es escaneado, esto puede devolver poco o nada.
    (Cuando tengas Azure, aquí se reemplaza por Document Intelligence.)
    """
    doc = fitz.open(pdf_path)
    pages: List[PageText] = []
    try:
        for i in range(doc.page_count):
            page = doc.load_page(i)
            text = page.get_text("text") or ""
            pages.append(PageText(page=i + 1, text=text))
    finally:
        doc.close()
    return pages
