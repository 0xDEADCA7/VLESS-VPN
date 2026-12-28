// Картинки, которые скрипт создаёт в памяти: на странице их нет, поэтому показываем их pixels.js.
// Событие приходит раньше, чем браузер начнёт загрузку: она ждёт конца скрипта.
(() => {
  const { apply } = Reflect;
  const proto = HTMLImageElement.prototype;
  const { get, set, ...rest } = Object.getOwnPropertyDescriptor(proto, "src");
  const later = queueMicrotask;
  const send = EventTarget.prototype.dispatchEvent;
  const Message = MouseEvent; // единственное событие, которое передаёт сам элемент в другой мир
  Object.defineProperty(proto, "src", { ...rest, get, set: new Proxy(set, { apply(target, image, args) {
    later(() => { try { apply(send, document, [new Message("vless-image", { relatedTarget: image })]); } catch { /* не картинка */ } });
    return apply(target, image, args);
  } }) });
})();
