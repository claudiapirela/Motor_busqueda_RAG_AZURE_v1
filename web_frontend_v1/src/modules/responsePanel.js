import { state } from "../state.js";

export function ResponsePanel() {
  const card = document.createElement("section");
  card.className = "card";

  card.innerHTML = `
    <div class="card__header">
      <h2>Respuesta</h2>
    </div>
    <div class="card__body">
      <div id="answer" class="responseBox"></div>
    </div>
  `;

  // render inicial
  renderResponse(card);

  return card;
}

export function renderResponse(root) {
  const el = root.querySelector("#answer");
  el.textContent = state.answer || "";
}
