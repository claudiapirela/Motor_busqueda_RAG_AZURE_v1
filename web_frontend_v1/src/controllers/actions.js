/**
 * src/controllers/actions.js
 * Acciones de UI (botones):
 * - Consultar: llama al backend y actualiza state.answer + state.references
 * - Limpiar: resetea outputs (y opcionalmente inputs)
 *
 * Mantiene nombres consistentes con rag_query.py:
 *   query, user_groups, area, topk, min_score, top_docs
 */

// src/controllers/actions.js
// Acciones de UI (botones)

import { state, resetOutputs } from "../state.js";
import { run_rag } from "../modules/api.js";

/**
 * Construye el payload que se enviará al backend
 * (mismos nombres que rag_query.py).
 */
export function build_rag_payload() {
  return {
    query: state.query,
    user_groups: state.user_groups, // array, ej: ["G_GENERAL"]
    area: state.area || null,       // null => global
    topk: state.topk,
    min_score: state.min_score,
    top_docs: Number(state.top_docs) || 5, // OJO este número está fijo siempre será 5
    debug: !!state.debug,
  };
}

/**
 * Consultar:
 * - Llama backend real
 * - Actualiza state.answer + state.references
 * - Renderiza TODO (respuesta + refs + pdf)
 */
export async function handle_consult({ render_outputs }) {
  if (!state.query || !state.query.trim()) {
    state.answer = "Escribe una pregunta para poder consultar.";
    state.references = [];
    render_outputs?.();
    return;
  }

  resetOutputs();

  // feedback inmediato
  state.answer = "Consultando...";
  state.references = [];
  render_outputs?.();

  const payload = build_rag_payload();

  try {
    const result = await run_rag(payload);

    state.answer = result?.answer || "";
    state.references = result?.references || [];
    state.selectedRefIndex = 0;

    render_outputs?.();
  } catch (err) {
    state.answer = `Error en consulta: ${err?.message || String(err)}`;
    state.references = [];
    render_outputs?.();
  }
}

export function handle_clear({ reset_all, render_outputs }) {
  reset_all?.();
  render_outputs?.();
}
