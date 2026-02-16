import { build_pdf_url } from "./api.js";

/**
 * Visor PDF consistente con el resto de la UI.
 * - Mantiene iframe#pdfFrame (clave para openPdfAtReference)
 * - Mantiene "Abrir" funcional (cualquier doc/página)
 * - Elimina el “gap” inferior: layout flex + padding 0 + min-height 0
 */

export function PdfViewer() {
  const card = document.createElement("section");
  card.className = "card pdf-viewer";

  // IMPORTANTE: el card debe comportarse como columna
  card.style.display = "flex";
  card.style.flexDirection = "column";
  
  // Header
  const header = document.createElement("div");
  header.className = "card__header";
  header.textContent = "Visor PDF";

  // Body: sin padding, sin overflow raro, y ocupando TODO el alto disponible
  const body = document.createElement("div");
  body.className = "card__body";
  body.style.padding = "0 !important";
  body.style.margin = "0";
  body.style.overflow = "hidden";
  
 
 

  // Alto estable desde el inicio (como tu versión anterior)
  body.style.height = "520px";     // ajusta si quieres más alto
  body.style.minHeight = "520px";

  // Clave: para que el iframe “llene” el body SIN dejar hueco
  body.style.display = "flex";
  body.style.flexDirection = "column";

  const iframe = document.createElement("iframe");
  iframe.id = "pdfFrame";
  iframe.className = "pdf-frame";
  iframe.style.display = "block";
  iframe.style.width = "100%";
  iframe.style.height = "100%";
  iframe.style.border = "0";
  iframe.style.margin = "0";
  iframe.style.padding = "0";
  iframe.style.flex = "1 1 auto";
  iframe.style.minHeight = "0 !important";     // IMPORTANTÍSIMO en layouts flex para evitar “huecos”

  body.appendChild(iframe);
  card.appendChild(header);
  card.appendChild(body);

  return card;
}

export function openPdfAtReference(pdfViewerEl, ref) {
  if (!pdfViewerEl || !ref) return;

  const rel =
    ref.source_document ||
    ref.path ||
    ref.source ||
    ref.rel_path ||
    ref.file_name ||
    "";

  if (!rel) {
    console.error("[PDF] Referencia sin ruta de documento:", ref);
    clearPdfViewer(pdfViewerEl);
    return;
  }

  let url = build_pdf_url(rel);

  const page = Number(ref.page);
  if (!Number.isNaN(page) && page > 0) {
    url = `${url}#page=${page}`;
  }

  const iframe = pdfViewerEl.querySelector("#pdfFrame");
  if (!iframe) {
    console.error("[PDF] No existe iframe#pdfFrame dentro del PdfViewer()");
    return;
  }

  iframe.src = url;
}

export function clearPdfViewer(pdfViewerEl) {
  if (!pdfViewerEl) return;
  const iframe = pdfViewerEl.querySelector("#pdfFrame");
  if (iframe) iframe.src = "";
}
