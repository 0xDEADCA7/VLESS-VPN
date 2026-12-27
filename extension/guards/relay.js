// Передаёт фоновому процессу, что страница снимала отпечаток. Сам заметить это скрипт
// страницы (watch.js) может, а написать расширению нет. Имя события случайное и известно
// только им двоим: они договариваются до того, как запустятся скрипты сайта.
(() => {
  // Не randomUUID: на сайтах без https его нет.
  const channel = "vless-" + crypto.getRandomValues(new Uint32Array(4)).join("-");
  document.addEventListener(channel, (e) => {
    chrome.runtime.sendMessage({ cmd: "print", kind: String(e.detail) }).catch(() => {});
  });
  const tell = () => !document.dispatchEvent(new CustomEvent("vless-name", { detail: channel, cancelable: true }));
  if (!tell()) document.addEventListener("vless-ready", tell, { once: true });
})();
