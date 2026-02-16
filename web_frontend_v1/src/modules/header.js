export function Header() {
  const el = document.createElement("header");
  el.className = "header";

  el.innerHTML = `
    <img class="header__logo" src="./assets/logo-egana.png" alt="CIE Egaña" />
    <div class="header__title">
      <h1>Asistente de consultas de CIE</h1>
      <p>Mini-prototipo local (RAG + ACL)</p>
    </div>
  `;

  return el;
}
