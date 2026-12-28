// Замечает невидимые картинки с чужих сайтов. Первую браузер уже загрузил: узнать её размер заранее
// нельзя. Зато дальше эта картинка блокируется на всех сайтах, см. shorts.js.
(() => {
  const told = new Set();
  const tiny = (a, b) => a <= 2 && b <= 2;
  document.addEventListener("load", ({ target }) => {
    if (!(target instanceof HTMLImageElement)) return;
    const { currentSrc, naturalWidth, naturalHeight, width, height } = target;
    if (!/^https?:/.test(currentSrc) || told.has(currentSrc) || new URL(currentSrc).host === location.host) return;
    // Скрытые большие картинки бывают на обычных сайтах, а точку прячут только для слежки.
    const declared = target.hasAttribute("width") && target.hasAttribute("height") && tiny(width, height);
    if (!declared && !(tiny(naturalWidth, naturalHeight) && (tiny(width, height) || !target.checkVisibility({ visibilityProperty: true, opacityProperty: true })))) return;
    told.add(currentSrc);
    chrome.runtime.sendMessage({ cmd: "pixel", url: currentSrc }).catch(() => {});
  }, true);
})();
