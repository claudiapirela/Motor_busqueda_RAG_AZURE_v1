// src/modules/api.js
// API real contra Flask (api_server.py)

export const API_BASE = "http://127.0.0.1:5000";

/*** Agregado el jueves 05/02 a las 2:11 pm */
export function build_pdf_url(rel_path) {
  const p = String(rel_path || "").replace(/^\/+/, "");
  return `${API_BASE}/api/pdf?path=${encodeURIComponent(p)}`;
}

// Alias por compatibilidad (si otros módulos la usan)
export function pdf_url_for(rel_path) {
  return build_pdf_url(rel_path);
}
/************************************** */

/**
 * POST /api/rag
 * payload (mismos nombres que rag_query.py):
 * { query, user_groups, area, topk, min_score, top_docs, debug }
 */
export async function run_rag(payload) {
  const res = await fetch(`${API_BASE}/api/rag`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

  if (!res.ok) {
    const txt = await res.text().catch(() => "");
    throw new Error(`HTTP ${res.status} ${res.statusText} ${txt}`.trim());
  }
  return await res.json();
}

/**
 * URL para cargar PDF via Flask:
 * GET /api/pdf?path=<rel_path>
 */
// export function pdf_url_for(rel_path) {
//   return `${API_BASE}/api/pdf?path=${encodeURIComponent(rel_path)}`;
// }

