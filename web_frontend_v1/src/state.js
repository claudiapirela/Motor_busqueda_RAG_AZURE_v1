// Estado único de la app (simple y explícito)
export const state = {
  // Inputs (mantén nombres parecidos a rag_query.py)
  query: "",
  user_groups: ["G_GENERAL"],
  area: "",        // vacío => global
  topk: 12,
  min_score: 0.40,
  top_docs: 5,    //número de la lista de referencia que se muestran

  // Outputs
  answer: "Conecta run_rag() con tu implementación existente en app.py.",
  references: [],  // [{ rel_path, page, source, area, score }]
  selectedRefIndex: 0, // para abrir el primer doc en visor PDF
};

export function resetOutputs() {
  state.answer = "";
  state.references = [];
  state.selectedRefIndex = 0;
}

export function resetAll() {
  state.query = "";
  state.area = "";
  state.topk = 12;
  state.min_score = 0.40;
  state.top_docs = 5;      //número de la lista de referencia que se muestran
  resetOutputs();
}
