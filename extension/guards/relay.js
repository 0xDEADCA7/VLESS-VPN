// Передаёт фоновому процессу, что страница снимала отпечаток или запускала майнер. Сами заметить это
// скрипты страницы (watch.js, miner.js) могут, а написать расширению нет. Имя события случайное и
// известно только им: они договариваются до того, как запустятся скрипты сайта.
(() => {
  // Не randomUUID: на сайтах без https его нет.
  const channel = "vless-" + crypto.getRandomValues(new Uint32Array(4)).join("-");
  document.addEventListener(channel, async (e) => {
    const [kind, id, url] = String(e.detail).split(" ");
    if (kind !== "check") return void chrome.runtime.sendMessage({ cmd: "print", kind }).catch(() => {});
    const bad = await isMiner(url).catch(() => false);
    document.dispatchEvent(new CustomEvent(channel + "-stop", { detail: `${id} ${bad ? 1 : 0}` }));
  });

  // Код потока, который лежит отдельным файлом сайта. Обычно он уже в кэше браузера.
  async function isMiner(url) {
    const response = await fetch(url, { cache: "force-cache" });
    if (!response.ok || +response.headers.get("content-length") > 3e6) return false;
    const text = await response.text();
    return /cryptonight|randomx|coinhive|crypto-?loot/i.test(text) && /job_id|nonce/.test(text);
  }

  const tell = () => !document.dispatchEvent(new CustomEvent("vless-name", { detail: channel, cancelable: true }));
  if (!tell()) document.addEventListener("vless-ready", tell, { once: true });
})();
