// Замечает, что страница снимает отпечаток: выгружает небольшой холст с текстом
// или рассчитывает короткий звук. Обычные рисунки и чтение отдельных точек не считаются.
(() => {
  const { apply } = Reflect;
  const dispatch = EventTarget.prototype.dispatchEvent;
  const NativeEvent = CustomEvent;
  const page = document;
  const withText = new WeakSet();
  const told = new Set();
  let channel = "";
  page.addEventListener("vless-name", (e) => {
    channel = e.detail;
    e.preventDefault(); // «услышал»
  }, { once: true });
  apply(dispatch, page, [new NativeEvent("vless-ready")]);

  const report = (kind) => {
    if (!channel || told.has(kind)) return;
    told.add(kind);
    apply(dispatch, page, [new NativeEvent(channel, { detail: kind })]);
  };
  const before = (object, name, look) => {
    object[name] = new Proxy(object[name], { apply: (target, self, args) => {
      try { look(self); } catch { /* чужой объект: ошибку покажет сам браузер */ }
      return apply(target, self, args);
    } });
  };

  for (const proto of [CanvasRenderingContext2D.prototype, OffscreenCanvasRenderingContext2D.prototype]) {
    for (const name of ["fillText", "strokeText"]) before(proto, name, (context) => withText.add(context.canvas));
  }
  const exported = (canvas) => { if (withText.has(canvas) && canvas.width * canvas.height <= 200000) report("canvas"); };
  before(HTMLCanvasElement.prototype, "toDataURL", exported);
  before(HTMLCanvasElement.prototype, "toBlob", exported);
  before(OffscreenCanvas.prototype, "convertToBlob", exported);
  before(OfflineAudioContext.prototype, "startRendering", (audio) => { if (audio.length <= 48000) report("audio"); });
})();
