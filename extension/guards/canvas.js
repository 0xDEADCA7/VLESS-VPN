// Подмена отпечатка Canvas. Работает в самой странице до её скриптов и в фоновых потоках (workers.js).
// У части точек меняется младший бит цвета: глазом не видно, а отпечаток другой.
// Рисунок шума один на всю страницу, поэтому повторные чтения совпадают.
(globalThis.vlessGuards ??= []).push([() => {
  const seed = crypto.getRandomValues(new Uint32Array(1))[0];
  const { apply } = Reflect;
  // В фоновом потоке есть только OffscreenCanvas.
  const page2d = globalThis.CanvasRenderingContext2D?.prototype;
  const pageCanvas = globalThis.HTMLCanvasElement?.prototype;
  const { getImageData: read, putImageData: write, drawImage: draw } = page2d ?? {};
  const context = pageCanvas?.getContext;
  const contextOff = OffscreenCanvas.prototype.getContext;
  const create = globalThis.Document?.prototype.createElement;

  // Proxy, а не своя функция: для страницы она выглядит как встроенная.
  const wrap = (object, name, handler) => {
    const property = Object.getOwnPropertyDescriptor(object, name);
    const key = property?.value ? "value" : "get";
    if (property?.[key]) Object.defineProperty(object, name, { ...property, [key]: new Proxy(property[key], { apply: handler }) });
  };

  // Бит ставится, а не прибавляется: от чтения и записи по кругу шум не растёт.
  function addNoise(data, left, top, width) {
    for (let i = 0; i < data.length; i += 4) {
      const at = i >> 2;
      let h = seed ^ Math.imul(left + at % width, 0x9e3779b1) ^ Math.imul(top + (at / width | 0), 0x85ebca6b);
      h = Math.imul(h ^ h >>> 15, 0x2c1b3c6d);
      h ^= h >>> 13;
      if ((h & 7) || !data[i + 3]) continue;
      const channel = i + (h >>> 4) % 3;
      data[channel] = data[channel] & 254 | h >>> 9 & 1;
    }
  }

  function noisyCopy(canvas) {
    const { width, height } = canvas;
    const offscreen = canvas instanceof OffscreenCanvas;
    const copy = offscreen ? new OffscreenCanvas(width, height) : apply(create, document, ["canvas"]);
    copy.width = width;
    copy.height = height;
    const ctx = apply(offscreen ? contextOff : context, copy, ["2d", { willReadFrequently: true }]);
    const [draws, reads, writes] = offscreen ? offscreenMethods : [draw, read, write];
    apply(draws, ctx, [canvas, 0, 0]);
    const image = apply(reads, ctx, [0, 0, width, height]);
    addNoise(image.data, 0, 0, width);
    apply(writes, ctx, [image, 0, 0]);
    return copy;
  }
  const off2d = OffscreenCanvasRenderingContext2D.prototype;
  const offscreenMethods = [off2d.drawImage, off2d.getImageData, off2d.putImageData];

  // Если копия не удалась (пустой холст, чужая картинка), отвечает сам браузер, со своей обычной ошибкой.
  const exportNoisy = (target, self, args) => {
    let source = self;
    try { source = noisyCopy(self); } catch { /* source остаётся прежним */ }
    return apply(target, source, args);
  };
  if (pageCanvas) {
    wrap(pageCanvas, "toDataURL", exportNoisy);
    wrap(pageCanvas, "toBlob", exportNoisy);
  }
  wrap(OffscreenCanvas.prototype, "convertToBlob", exportNoisy);

  for (const proto of page2d ? [page2d, off2d] : [off2d]) {
    wrap(proto, "getImageData", (target, self, args) => {
      const image = apply(target, self, args);
      if (image.data instanceof Uint8ClampedArray) {
        addNoise(image.data, Math.min(args[0], args[0] + args[2]) | 0, Math.min(args[1], args[1] + args[3]) | 0, image.width);
      }
      return image;
    });
  }

  for (const GL of [globalThis.WebGLRenderingContext, globalThis.WebGL2RenderingContext]) {
    if (!GL) continue;
    const { getParameter } = GL.prototype;
    wrap(GL.prototype, "readPixels", (target, self, args) => {
      apply(target, self, args);
      const [x, y, width, height, , , pixels] = args;
      // Мелкие чтения и расчёты на видеокарте не трогаем: там важен каждый бит.
      if (pixels instanceof Uint8Array && width * height >= 256 && !apply(getParameter, self, [self.FRAMEBUFFER_BINDING])) {
        addNoise(pixels.subarray(args[7] ?? 0, (args[7] ?? 0) + width * height * 4), x, y, width);
      }
    });
  }

  // Размеры текста выдают установленные шрифты. Сдвиг меньше тысячной доли точки.
  const scale = 1 + (seed % 1000 - 500) * 1e-8;
  for (const name of Object.getOwnPropertyNames(TextMetrics.prototype)) {
    wrap(TextMetrics.prototype, name, (target, self, args) => {
      const value = apply(target, self, args);
      return typeof value === "number" ? value * scale : value;
    });
  }
}]);
