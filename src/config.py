from dataclasses import dataclass
from pathlib import Path
import os

@dataclass
class Config:
    # Rutas
    project_root: Path
    input_dir: Path
    output_dir: Path
    chunks_store_dir: Path
    acl_csv_path: Path

    # Chunking
    # Tamaño objetivo (tokens) y solapamiento. En MVP usamos tiktoken para contar tokens.
    chunk_tokens: int = 650
    chunk_overlap: int = 80

    # Embeddings
    openai_api_key: str = ""
    embedding_model: str = "text-embedding-3-small"

    # Límite de batch para embeddings (evita requests enormes)
    embed_batch_size: int = 64

def load_config() -> Config:
    root = Path(__file__).resolve().parents[1]  # etl_graphrag_mvp/
    cfg = Config(
        project_root=root,
        input_dir=root / "input_pdfs",
        output_dir=root / "output",
        chunks_store_dir=root / "output" / "chunks_store",
        acl_csv_path=root / "acl_mapping.csv",
        openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
        embedding_model=os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small").strip(),
    )
    return cfg
