// console.log("main.js cargó OK");
// document.getElementById("app").innerHTML = "<h1 style='color:white;padding:20px'>Frontend OK</h1>";


import { state, resetAll } from "./state.js";
import { handle_consult, handle_clear } from "./controllers/actions.js";

import { Header } from "./modules/header.js";
import { QueryPanel } from "./modules/queryPanel.js";
import { ResponsePanel, renderResponse } from "./modules/responsePanel.js";
import { ReferencesPanel, renderReferences } from "./modules/referencesPanel.js";
// ✅ IMPORT CORRECTO (frontend)
import { PdfViewer, openPdfAtReference, clearPdfViewer } from "./modules/pdfViewer.js";



const app = document.getElementById("app");
if (!app) throw new Error("No se encontró el contenedor #app en index.html");

// ---------- Layout base ----------
const header = Header();

const main = document.createElement("main");
main.className = "main";

const leftCol = document.createElement("div");
leftCol.className = "leftCol";

const rightCol = document.createElement("div");
rightCol.className = "rightCol";

// ---------- Panels ----------
const queryPanel = QueryPanel({
  onConsult: on_consult_click,
  onClear: on_clear_click,
});

const responsePanel = ResponsePanel();
const referencesPanel = ReferencesPanel({ onOpenRef: handleOpenReference });
const pdfViewer = PdfViewer();

leftCol.appendChild(queryPanel);
leftCol.appendChild(responsePanel);

rightCol.appendChild(referencesPanel);
rightCol.appendChild(pdfViewer);

main.appendChild(leftCol);
main.appendChild(rightCol);

app.appendChild(header);
app.appendChild(main);

// ---------- Render helpers ----------
function render_response() {
  renderResponse(responsePanel);
}

function render_references() {
  renderReferences(referencesPanel, handleOpenReference);
}

// abre automáticamente el primer PDF si existe
// function open_pdf_first() {
//   const first = state.references?.[0];
//   // Si hay referencias, abre la primera.
//   if (first) {
//     openPdfAtReference(pdfViewer, first);
//     return;
//   }
//   // Si NO hay referencias, limpia el visor (evita que quede el PDF anterior "pegado").
//   clearPdfViewer(pdfViewer);
// }

// ============== 12/02 no parecia la lista de referencia
function open_pdf_smart_default() {
  // Si el usuario ya seleccionó una referencia, respétala.
  const idx = state.selectedRefIndex;
  if (idx !== null && idx !== undefined && state.references?.[idx]) {
    openPdfAtReference(pdfViewer, state.references[idx]);
    return;
  }

  // Si no hay selección, abre la primera (si existe)
  const first = state.references?.[0];
  if (first) {
    openPdfAtReference(pdfViewer, first);
    return;
  }

  // Si no hay referencias, limpia
  clearPdfViewer(pdfViewer);
}
// ==============================================

// function rerenderOutputs() {
//   render_response();
//   render_references();
//   open_pdf_first();
// }

// ================ porque cambie 12/02 la lista de referecia
function rerenderOutputs() {
  render_response();
  render_references();
  open_pdf_smart_default();
}
//==================================================

// ---------- Actions ----------
async function on_consult_click() {
  await handle_consult({
    render_outputs: rerenderOutputs
  });
}


function on_clear_click({ ui }) {
  resetAll();

  if (ui) {
    ui.$groups.value = "G_GENERAL";
    ui.$area.value = "";
    ui.$topk.value = 12;
    ui.$minScore.value = 0.4;
    ui.$query.value = "";
  }

  handle_clear({
    reset_all: () => {},
    render_outputs: rerenderOutputs
  });
}


function handleOpenReference(idx) {
  const ref = state.references?.[idx];
  openPdfAtReference(pdfViewer, ref);
}

// Render inicial
rerenderOutputs();
