from __future__ import annotations

import os
from flask import Flask, request, jsonify, send_file, abort
from flask_cors import CORS
from pathlib import Path
from dotenv import load_dotenv

# IMPORTANTE:
# Ajusta este import al nombre real de tu función estructurada.
# Abajo te indico exactamente qué función debes exponer desde rag_query.py.
# from src.local_rag.rag_query import run_rag_structured  # <-- la crearemos en PASO 2
#from deprecated._05_rag_answer2 import answer_rag_azure # <--- est ose agrego hoy 10/02/2026
#from azure_search._05_rag_answer import answer_rag_azure

from src.azure_search._05_rag_answer import answer_rag_azure  # <========= se agrego hoy 11/02/2026


import inspect
print("[DEBUG] answer_rag_azure loaded from:", inspect.getsourcefile(answer_rag_azure))

# ==========================
# Cargar .env del proyecto (ROBUSTO)
# ==========================
from pathlib import Path
from dotenv import load_dotenv

def _find_env(start: Path) -> Path | None:
    """
    Busca .env desde 'start' hacia arriba (máximo 6 niveles).
    Devuelve el Path si existe, si no None.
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

import os
print("[ENV] AZURE_SEARCH_ENDPOINT =", os.getenv("AZURE_SEARCH_ENDPOINT"))
print("[ENV] AZURE_SEARCH_INDEX    =", os.getenv("AZURE_SEARCH_INDEX"))



APP = Flask(__name__)
CORS(APP, resources={r"/api/*": {"origins": "*"}})  # simple para desarrollo local

# ============================== Agreagado el 04/02/2026 a las 13:50
@APP.post("/api/rag")
def api_rag():
    """
    Recibe JSON del frontend y devuelve:
      { "answer": "...", "references": [...] }
    """
    data = request.get_json(force=True) or {}

    query = (data.get("query") or "").strip()
    user_groups = data.get("user_groups") or []
    area = data.get("area") or None
    topk = int(data.get("topk") or 12)
    min_score = float(data.get("min_score") or 0.4)
    top_docs = int(data.get("top_docs") or 1)
    
    #debug = bool(data.get("debug") or False)
    debug_raw = data.get("debug", False)
    debug = str(debug_raw).strip().lower() in ("1", "true", "yes", "y", "on")


    if not query:
      return jsonify({"answer": "Escribe una pregunta para poder consultar.", "references": []})

    try:
      # result = run_rag_structured( <====== Se camabia ehoy 10/02 por usar ahora AZURE
      result = answer_rag_azure(
          query=query,
          user_groups=user_groups,
          area=area,
          topk=topk,
          min_score=min_score,
          top_docs=top_docs,
          debug=debug,
      )
      return jsonify(result)
    except Exception as e:
      return jsonify({"answer": f"Error backend: {str(e)}", "references": []}), 500
# =====================

# Root seguro de PDFs (solo se puede servir desde aquí)
PDF_ROOT = (Path(__file__).resolve().parents[2] / "input_pdfs").resolve()
# Explicación: .../etl_graphrag_mvp/src/local_rag/api_server.py -> parents[2] apunta a etl_graphrag_mvp/


def _safe_pdf_path(rel_path: str) -> Path:
    """
    Convierte 'Prisma4/P4_PRISMA MOBILE.pdf' en una ruta real dentro de input_pdfs.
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
    Ej: /api/pdf?path=Prisma4/P4_PRISMA%20MOBILE.pdf
    """
    # rel_path = request.args.get("path", "").strip() <=== 11/02 se comento y se agregó lo de abajo
    rel_path = (
    request.args.get("path")
    or request.args.get("file")
    or request.args.get("source_document")
)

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
    # Backend en 5000
    # APP.run(host="127.0.0.1", port=5000, debug=True)
    APP.run(host="127.0.0.1", port=5000, debug=False)
