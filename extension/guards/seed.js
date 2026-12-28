// Первый в наборе подмен. Число, от которого зависит искажение: у каждой загрузки страницы своё.
// Вложенная страница того же сайта берёт его у внешней: иначе сайт открыл бы десяток таких страниц и усреднил бы искажения.
globalThis.vlessSeed = (() => {
  let seed = crypto.getRandomValues(new Uint32Array(1))[0];
  const page = globalThis.document;
  if (!page) return seed; // фоновый поток
  const question = new CustomEvent("vless-seed", { detail: {} });
  try {
    if (parent !== globalThis) Reflect.apply(EventTarget.prototype.dispatchEvent, parent.document, [question]);
    seed = question.detail.seed ?? seed;
  } catch { /* внешняя страница с другого сайта */ }
  page.addEventListener("vless-seed", ({ detail }) => { detail.seed = seed; });
  return seed;
})();
