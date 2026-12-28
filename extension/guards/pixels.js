// Невидимые картинки с чужих сайтов. Если точечный размер указан на странице, картинка не загружается вовсе.
// Если размер виден только после загрузки, адрес запоминается и дальше блокируется на всех сайтах, см. shorts.js.
(() => {
  const EMPTY = "data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==";
  const told = new Set();
  const cleared = new Map(); // элемент -> адрес, который у него был
  const tiny = (a, b) => a <= 2 && b <= 2;

  const mainDomain = (host) => {
    const parts = host.split(".");
    const double = /^[a-z]{2}$/.test(parts.at(-1)) && /^(co|com|net|org|gov|edu|ac)$/.test(parts.at(-2));
    return parts.slice(double ? -3 : -2).join(".");
  };
  const here = location.hostname || (URL.canParse(document.baseURI) ? new URL(document.baseURI).hostname : ""); // у встроенных кадров своего адреса нет
  const foreign = (url) => /^https?:/.test(url) && new URL(url).hostname !== here && (/^[\d.]+$/.test(here) || mainDomain(new URL(url).hostname) !== mainDomain(here));

  // Размер, указанный на странице: стиль важнее атрибута. null, если не указан.
  function declared(el, side) {
    const style = el.style?.[side];
    if (style) return style.endsWith("px") ? parseFloat(style) : null;
    const attribute = el.getAttribute(side);
    return /^\s*\d/.test(attribute ?? "") && !attribute.includes("%") ? parseFloat(attribute) : null;
  }
  function isSmall(el) {
    const width = declared(el, "width"), height = declared(el, "height");
    if (width !== null && height !== null) {
      if (!tiny(width, height)) return false;
      // Размер 1×1 в атрибутах бывает у обычных картинок, которые растягивает стиль страницы.
      const box = el.isConnected && getComputedStyle(el);
      return !box || !(parseFloat(box.width) > 2 || parseFloat(box.height) > 2);
    }
    if (width === null && height === null && el.isConnected && !el.style?.width && !el.style?.height) {
      const box = getComputedStyle(el); // размер из таблицы стилей; у незагруженной картинки без размера здесь 0 или auto
      return tiny(parseFloat(box.width), parseFloat(box.height)) && parseFloat(box.width) > 0 && parseFloat(box.height) > 0;
    }
    return false;
  }

  const nameOf = (el) => ({ OBJECT: "data", VIDEO: "poster" }[el.tagName] ?? "src"); // где у элемента лежит адрес картинки
  const addressOf = (el) => (el instanceof HTMLImageElement && el.currentSrc) || el[nameOf(el)];
  const backgroundOf = (el) => (el.style?.backgroundImage.match(/url\("(.+?)"\)/)?.[1] ?? "");
  const absolute = (url) => (URL.canParse(url, document.baseURI) ? new URL(url, document.baseURI).href : "");

  const tell = (url, wrong = false) => chrome.runtime.sendMessage({ cmd: "pixel", url, wrong }).catch(() => {});
  // Chrome мог успеть открыть соединение, и в следующий раз запрос ушёл бы раньше проверки. Поэтому адрес запоминаем.
  // Firefox придерживает каждый запрос, ему это не нужно.
  function remember(el) {
    const { url } = cleared.get(el) ?? {};
    if (!url || told.has(url) || navigator.userAgent.includes("Firefox")) return;
    told.add(url);
    tell(url);
  }
  addEventListener("pagehide", () => { for (const el of cleared.keys()) remember(el); });

  // Стиль растянул картинку уже после проверки: значит, она настоящая.
  const watchSize = new ResizeObserver((entries) => {
    for (const { target, contentRect } of entries) {
      if (tiny(contentRect.width, contentRect.height)) continue;
      watchSize.unobserve(target);
      const saved = cleared.get(target);
      cleared.delete(target);
      if (!saved || target.getAttribute(nameOf(target)) !== EMPTY) continue;
      const restore = () => {
        if (saved.srcset) target.setAttribute("srcset", saved.srcset);
        target.setAttribute(nameOf(target), saved.src);
      };
      if (told.delete(saved.url)) tell(saved.url, true).then(restore);
      else restore();
    }
  });

  function checkImage(el) {
    const url = el.srcset ? addressOf(el) || absolute(el.srcset.trim().split(/[\s,]/)[0]) : el[nameOf(el)];
    if (!foreign(url) || !isSmall(el)) return;
    cleared.set(el, { url, src: el.getAttribute(nameOf(el)) ?? "", srcset: el.getAttribute("srcset") });
    el.removeAttribute("srcset");
    el.setAttribute(nameOf(el), EMPTY); // пустая точка вместо чужой: страница считает, что всё загрузилось
    if (el.isConnected) watchSize.observe(el);
    setTimeout(remember, 1000, el);
  }
  function checkBackground(el) {
    const url = absolute(backgroundOf(el));
    const width = declared(el, "width"), height = declared(el, "height");
    if (width === null || height === null || !tiny(width, height) || !foreign(url)) return;
    cleared.set(el, { url });
    el.style.backgroundImage = "none";
    setTimeout(remember, 1000, el);
  }

  const IMAGES = "img, input[type=image], embed, object, video[poster]", BACKGROUNDS = "[style*='url(']";
  const inside = (node, selector) => (node.nodeType !== 1 ? [] : [...(node.matches(selector) ? [node] : []), ...(node.firstElementChild ? node.querySelectorAll(selector) : [])]);
  new MutationObserver((changes) => {
    const nodes = new Set(changes.flatMap(({ type, target, addedNodes }) => (type === "attributes" ? [target] : [...addedNodes])));
    // Фон первым: проверка размера картинок заставляет браузер разобрать стили и начать загрузку фона.
    for (const node of nodes) for (const el of inside(node, BACKGROUNDS)) checkBackground(el);
    for (const node of nodes) for (const el of inside(node, IMAGES)) checkImage(el);
  }).observe(document, { childList: true, subtree: true, attributes: true, attributeFilter: ["src", "srcset", "data", "poster"] });

  // Картинка из памяти страницы, см. images.js.
  document.addEventListener("vless-image", ({ relatedTarget: image }) => {
    if (!(image instanceof HTMLImageElement)) return;
    checkImage(image);
    if (!cleared.has(image)) image.addEventListener("load", () => notice(image), { once: true });
  });

  function notice(image) {
    const { currentSrc, naturalWidth, naturalHeight, width, height } = image;
    if (!foreign(currentSrc) || told.has(currentSrc) || !tiny(naturalWidth, naturalHeight)) return;
    // Растянутая точка может быть фоном или линией, а спрятанную ставят только для слежки.
    if (image.isConnected && !tiny(width, height) && image.checkVisibility({ visibilityProperty: true, opacityProperty: true })) return;
    told.add(currentSrc);
    tell(currentSrc);
  }
  document.addEventListener("load", ({ target }) => { if (target instanceof HTMLImageElement) notice(target); }, true);

  /* --- Firefox придерживает запрос и спрашивает, точка ли это. См. firefox/rules.js --- */

  function find(url) {
    for (const saved of cleared.values()) if (saved.url === url) return true;
    let seen = false;
    for (const el of document.querySelectorAll(IMAGES)) {
      if (addressOf(el) !== url && el[nameOf(el)] !== url) continue;
      if (!isSmall(el)) return false;
      seen = true;
    }
    return seen || null; // null: такой картинки на странице пока нет
  }
  chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
    if (msg.cmd !== "isPixel") return;
    const url = msg.url;
    const answer = () => {
      const found = find(url);
      if (found === null && document.readyState === "loading") return false; // браузер загружает заранее то, до чего страница ещё не дошла
      reply(!!found);
      return true;
    };
    if (answer()) return;
    const timer = setInterval(() => { if (answer()) clearInterval(timer); }, 20);
    return true;
  });
})();
