import { state } from "../state.js";

export function ReferencesPanel({ onOpenRef }) {
  const card = document.createElement("section");
  card.className = "card";

  card.innerHTML = `
    <div class="card__header">
        <h2>Referencias</h2>
    </div>
    <div class="card__body refsBody">
        <div class="refsList"></div>
    </div>
   `;


  renderReferences(card, onOpenRef);
  return card;
}

export function renderReferences(root, onOpenRef) {
  const $refs = root.querySelector(".refsList");
  $refs.innerHTML = "";

  if (!state.references || state.references.length === 0) {
    $refs.innerHTML = `<div class="hint">—</div>`;
    return;
  }

  state.references.forEach((ref, idx) => {
    const item = document.createElement("div");
    item.className = "refItem";


    /* const title = ref.source || ref.rel_path || "Documento"; */
    // Antes:
    //// const title = ref.source || ref.rel_path || "Documento";

    // Después (más robusto):
    const title =
      ref.file_name ||
      (ref.source_document ? ref.source_document.split("/").pop() : "") ||
      "Documento";


    const meta = `pág. ${ref.page ?? "?"} · área: ${ref.area ?? "-"} · score: ${ref.score ?? "-"}`;

    item.innerHTML = `
      <div class="refTop">
        <div class="refTitle">${idx + 1}. ${title}</div>
        <a class="refOpen" href="#" data-idx="${idx}">Abrir</a>
      </div>
      <div class="refMeta">${meta}</div>
    `;

    item.querySelector(".refOpen").addEventListener("click", (e) => {
      e.preventDefault();
      state.selectedRefIndex = idx;
      onOpenRef?.(idx);
    });

    $refs.appendChild(item);
  });
}
