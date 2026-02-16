from __future__ import annotations

import os
from pathlib import Path
from flask import Flask, request, jsonify, send_file, abort
from flask_cors import CORS
from dotenv import load_dotenv

from src.azure_search._05_rag_answer import answer_rag_azure


# ==========================
# Cargar .env del proyecto (ROBUSTO)
# ==========================
def _find_env(start: Path) -> Path | None:
    """
    Busca .env desde 'start' hacia arriba (máximo 6 niveles).
    """
    cur = start
    for _ in range(6):
        candidate = cur / ".env"
        if candidate.exists():
            return candidate
        if cur.parent == cur:
            break
        cur = cur.parent
    return None


PROJECT_ROOT = Path(__file__).resolve()
env_path = _find_env(PROJECT_ROOT)

if env_path is None:
    print("[ENV] WARNING: No se encontró .env hacia arriba desde:", PROJECT_ROOT)
else:
    load_dotenv(dotenv_path=env_path, override=True)
    print("[ENV] Loaded .env from:", env_path)

print("[ENV] AZURE_SEARCH_ENDPOINT =", os.getenv("AZURE_SEARCH_ENDPOINT"))
print("[ENV] AZURE_SEARCH_INDEX    =", os.getenv("AZURE_SEARCH_INDEX"))


APP = Flask(__name__)
CORS(APP, resources={r"/api/*": {"origins": "*"}})  # desarrollo local


def _to_int(value, default: int) -> int:
    """
    Parse seguro a int:
    - None / "" => default
    - "5" => 5
    - 5 => 5
    Evita el bug típico de `or default` que fuerza default cuando value=0 o value="".
    """
    if value is None:
        return default
    if isinstance(value, str):
        value = value.strip()
        if value == "":
            return default
    try:
        return int(value)
    except Exception:
        return default


def _to_float(value, default: float) -> float:
    if value is None:
        return default
    if isinstance(value, str):
        value = value.strip()
        if value == "":
            return default
    try:
        return float(value)
    except Exception:
        return default


def _to_bool(value, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    s = str(value).strip().lower()
    return s in ("1", "true", "yes", "y", "on")


@APP.post("/api/rag")
def api_rag():
    """
    Recibe JSON del frontend y devuelve:
      { "answer": "...", "references": [...] }

    Espera payload:
      { query, user_groups, area, topk, min_score, top_docs, debug }
    """
    data = request.get_json(force=True) or {}

    query = (data.get("query") or "").strip()
    user_groups = data.get("user_groups") or []
    area = data.get("area") or None

    # Defaults razonables
    topk = _to_int(data.get("topk"), 12)
    min_score = _to_float(data.get("min_score"), 0.4)

    # ✅ IMPORTANTE: default 5 para que siempre haya lista de referencias visible en demo
    # (si el usuario quiere 1, que lo ponga explícito en la UI)
    top_docs = _to_int(data.get("top_docs"), 5)

    debug = _to_bool(data.get("debug"), False)

    if not query:
        return jsonify({"answer": "Escribe una pregunta para poder consultar.", "references": []})

    # Log mínimo para diagnóstico (puedes dejarlo para demo)
    print(f"[API/RAG] query='{query[:60]}' groups={user_groups} area={area} topk={topk} min_score={min_score} top_docs={top_docs} debug={debug}")

    try:
        result = answer_rag_azure(
            query=query,
            user_groups=user_groups,
            area=area,
            topk=topk,
            min_score=min_score,
            top_docs=top_docs,
            debug=debug,
        )

        # Blindaje: asegurar estructura consistente
        answer = result.get("answer", "")
        refs = result.get("references", []) or []

        # ✅ Asegura que el backend no devuelva más de top_docs
        refs = refs[:top_docs]

        return jsonify({"answer": answer, "references": refs})

    except Exception as e:
        return jsonify({"answer": f"Error backend: {str(e)}", "references": []}), 500


# Root seguro de PDFs (solo se puede servir desde aquí)
PDF_ROOT = (Path(__file__).resolve().parents[2] / "input_pdfs").resolve()


def _safe_pdf_path(rel_path: str) -> Path:
    """
    Convierte ruta relativa en ruta real dentro de input_pdfs.
    Bloquea ataques tipo '../../'.
    """
    p = (PDF_ROOT / rel_path).resolve()
    if not str(p).startswith(str(PDF_ROOT)):
        raise ValueError("Invalid path")
    if not p.exists() or not p.is_file():
        raise FileNotFoundError("PDF not found")
    return p


@APP.get("/api/pdf")
def api_pdf():
    """
    Sirve el PDF por ruta relativa dentro de input_pdfs.
    Ej: /api/pdf?path=Portal%20del%20empleado/2024_07_16%20Manual%20Solicitudes%20de%20EPIs_ver2.pdf
    """
    rel_path = (
        request.args.get("path")
        or request.args.get("file")
        or request.args.get("source_document")
        or ""
    ).strip()

    if not rel_path:
        abort(400, "Missing path")

    try:
        pdf_path = _safe_pdf_path(rel_path)
    except ValueError:
        abort(400, "Invalid path")
    except FileNotFoundError:
        abort(404, "Not found")

    return send_file(pdf_path, mimetype="application/pdf", as_attachment=False)


if __name__ == "__main__":
    APP.run(host="127.0.0.1", port=5000, debug=False)
