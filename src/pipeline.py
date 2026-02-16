from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Any

import pandas as pd
from dotenv import load_dotenv
from openai import OpenAI

from src.config import load_config
from src.acl import load_acl_rules, resolve_allowed_groups
from src.pdf_extract import extract_pdf_text_by_page
from src.normalize import normalize_text
from src.chunking import chunk_text_by_tokens
from src.embeddings import embed_texts_openai
from src.utils import file_sha256, stable_chunk_id, doc_id_from_relative_path

MANIFEST_PATH = "output/manifest.json"
EMBEDDINGS_PARQUET = "output/embeddings.parquet"

def load_manifest(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {"documents": {}}
    return json.loads(path.read_text(encoding="utf-8"))

def save_manifest(path: Path, manifest: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

def write_chunk_text(chunks_store_dir: Path, area: str, chunk_id: str, header: str, body: str) -> str:
    """
    Guarda texto del chunk SOLO on-prem.
    Lo guardamos dentro de chunks_store/<AREA>/<chunk_id>.txt
    Devuelve el path guardado (string).
    """
    area_dir = chunks_store_dir / area
    area_dir.mkdir(parents=True, exist_ok=True)

    out_path = area_dir / f"{chunk_id}.txt"
    out_path.write_text(f"{header}\n---\n{body}\n", encoding="utf-8")
    return str(out_path)

def infer_area(input_dir: Path, pdf_path: Path) -> str:
    """
    El área es la carpeta de primer nivel dentro de input_dir.
    Ej:
      input_dir = .../input_pdfs
      pdf_path  = .../input_pdfs/Seguridad/sub/doc.pdf
      area = 'Seguridad'
    """
    rel = pdf_path.relative_to(input_dir)
    parts = rel.parts
    return parts[0] if len(parts) > 1 else "SIN_AREA"

def rel_path_posix(input_dir: Path, pdf_path: Path) -> str:
    """
    Ruta relativa en formato POSIX (con '/'), estable para reglas ACL.
    """
    return pdf_path.relative_to(input_dir).as_posix()

def main() -> None:
    load_dotenv()
    cfg = load_config()

    if not cfg.openai_api_key:
        raise RuntimeError("Falta OPENAI_API_KEY en .env (en la raíz del proyecto)")

    client = OpenAI(api_key=cfg.openai_api_key)

    rules = load_acl_rules(cfg.acl_csv_path)
    default_groups = ["G_GENERAL"]

    manifest_path = cfg.project_root / MANIFEST_PATH
    embeddings_path = cfg.project_root / EMBEDDINGS_PARQUET
    manifest = load_manifest(manifest_path)

    rows: List[Dict[str, Any]] = []
    texts_to_embed: List[str] = []
    pending_meta: List[Dict[str, Any]] = []

    # ✅ CLAVE: búsqueda recursiva
    pdf_files = sorted(cfg.input_dir.rglob("*.pdf"))

    for pdf_path in pdf_files:
        area = infer_area(cfg.input_dir, pdf_path)
        rel_posix = rel_path_posix(cfg.input_dir, pdf_path)

        # doc_id estable por ruta relativa (evita colisiones)
        doc_id = doc_id_from_relative_path(rel_posix)

        sha = file_sha256(pdf_path)
        prev = manifest["documents"].get(doc_id)

        # Incremental: si el hash no cambió, saltamos
        if prev and prev.get("sha256") == sha:
            print(f"[SKIP] {rel_posix} (sin cambios)")
            continue

        # Resolver ACL en base a (area + rel_path)
        allowed_groups = resolve_allowed_groups(
            area=area,
            rel_path_posix=rel_posix,
            rules=rules,
            default_groups=default_groups,
        )

        print(f"[PROCESS] {rel_posix} | doc_id={doc_id} | area={area} | groups={allowed_groups}")

        pages = extract_pdf_text_by_page(pdf_path)

        for p in pages:
            norm = normalize_text(p.text)
            if not norm:
                continue

            chunks = chunk_text_by_tokens(
                norm,
                chunk_tokens=cfg.chunk_tokens,
                overlap=cfg.chunk_overlap,
            )

            for ch in chunks:
                # hash rápido del contenido (MVP). Puedes cambiar a sha256 si quieres máxima estabilidad.
                content_hash = str(abs(hash(ch.text)))
                chunk_id = stable_chunk_id(doc_id, p.page, ch.chunk_index, content_hash)

                header = (
                    f"DOC_ID: {doc_id}\n"
                    f"REL_PATH: {rel_posix}\n"
                    f"AREA: {area}\n"
                    f"SOURCE_PATH: {str(pdf_path)}\n"
                    f"PAGE: {p.page}\n"
                    f"SECTION: \n"
                    f"ALLOWED_GROUPS: {';'.join(allowed_groups)}\n"
                    f"CHUNK_ID: {chunk_id}\n"
                )

                # Guardado on-prem: chunks_store/<AREA>/<chunk_id>.txt
                text_store_path = write_chunk_text(cfg.chunks_store_dir, area, chunk_id, header, ch.text)

                meta = {
                    "chunk_id": chunk_id,
                    "doc_id": doc_id,
                    "area": area,
                    "rel_path": rel_posix,
                    "source_path": str(pdf_path),
                    "page": int(p.page),
                    "section": "",
                    "allowed_groups": allowed_groups,
                    "text_store_path": text_store_path,  # solo on-prem
                }

                texts_to_embed.append(ch.text)
                pending_meta.append(meta)

        manifest["documents"][doc_id] = {
            "filename": pdf_path.name,
            "rel_path": rel_posix,
            "area": area,
            "path": str(pdf_path),
            "sha256": sha,
        }

    if not texts_to_embed:
        save_manifest(manifest_path, manifest)
        print("[OK] No hay documentos nuevos para procesar.")
        return

    print(f"[EMBED] Generando embeddings para {len(texts_to_embed)} chunks | model={cfg.embedding_model}")

    i = 0
    while i < len(texts_to_embed):
        batch_texts = texts_to_embed[i : i + cfg.embed_batch_size]
        batch_meta = pending_meta[i : i + cfg.embed_batch_size]

        embs = embed_texts_openai(client, cfg.embedding_model, batch_texts)

        for meta, emb in zip(batch_meta, embs):
            row = dict(meta)
            row["embedding"] = emb
            rows.append(row)

        i += cfg.embed_batch_size
        print(f"  - {min(i, len(texts_to_embed))}/{len(texts_to_embed)}")

    df = pd.DataFrame(rows)
    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    df.to_parquet(embeddings_path, index=False)

    save_manifest(manifest_path, manifest)

    print(f"[DONE] embeddings.parquet: {embeddings_path}")
    print(f"[DONE] chunks_store (texto on-prem): {cfg.chunks_store_dir}")

if __name__ == "__main__":
    main()
