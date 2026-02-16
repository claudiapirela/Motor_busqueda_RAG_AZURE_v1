import { state } from "../state.js";


export function QueryPanel({ onConsult, onClear }) {
  const card = document.createElement("section");
  card.className = "card";

  // UI (mantén IDs uniformes)
  card.innerHTML = `
    <div class="card__header">
      <h2>Búsqueda de Información</h2>
      <span class="hint">Mini-prototipo local (RAG + ACL)</span>
    </div>

    <div class="card__body">
      <div class="row">
        <div class="field">
          <label for="user_groups">Grupo</label>
          <select id="user_groups" class="select">
            <option value="G_GENERAL">G_GENERAL</option>
            <option value="G_SST">G_SST</option>
            <option value="G_DIRECCION">G_DIRECCION</option>
          </select>
        </div>

        <div class="field">
          <label for="area">Área (opcional)</label>
          <input id="area" class="input" placeholder="Ej: Capto4 (vacío = global)" />
        </div>

        <div class="field">
          <label for="topk">topk</label>
          <input id="topk" class="input" type="number" min="1" step="1" />
        </div>

        <div class="field">
          <label for="min_score">min_score</label>
          <input id="min_score" class="input" type="number" min="0" max="1" step="0.05" />
        </div>
      </div>

      <div class="field">
        <label for="query">Pregunta</label>
        <textarea id="query" class="textarea" placeholder="Escribe tu consulta..."></textarea>
      </div>

      <div class="actions">
        <button id="btn_consultar" class="btn btn--primary">Consultar</button>
        <button id="btn_limpiar" class="btn btn--ghost">Limpiar</button>
      </div>

      <div class="hint">
        Tip: si escribes un área en la pregunta (ej. “en CieP3”), luego lo haremos inferir automáticamente como en rag_query.py.
      </div>
    </div>
  `;

  // Bind valores iniciales desde state
  const $groups = card.querySelector("#user_groups");
  const $area = card.querySelector("#area");
  const $topk = card.querySelector("#topk");
  const $minScore = card.querySelector("#min_score");
  const $query = card.querySelector("#query");

  $groups.value = state.user_groups[0] || "G_GENERAL";
  $area.value = state.area;
  $topk.value = state.topk;
  $minScore.value = state.min_score;
  $query.value = state.query;

  // Listeners -> mantienen state alineado
  $groups.addEventListener("change", () => (state.user_groups = [$groups.value]));
  $area.addEventListener("input", () => (state.area = $area.value.trim()));
  $topk.addEventListener("input", () => (state.topk = Number($topk.value || 12)));
  $minScore.addEventListener("input", () => (state.min_score = Number($minScore.value || 0.4)));
  $query.addEventListener("input", () => (state.query = $query.value));

  card.querySelector("#btn_consultar").addEventListener("click", onConsult);

card.querySelector("#btn_limpiar").addEventListener("click", () => {
  // Este panel solo notifica.
  // El reseteo real del estado se centraliza en main.js (consistencia global).
  onClear?.({
    // También enviamos referencias a elementos si necesitas sincronizar inputs desde main.
    ui: { $groups, $area, $topk, $minScore, $query }
  });
});


  return card;
}
