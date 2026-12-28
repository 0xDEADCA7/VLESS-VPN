// Подмена отпечатка Canvas. Работает в самой странице до её скриптов и в фоновых потоках (workers.js).
// Узнают по краям букв и линий: их оттенки у каждого компьютера немного свои. Там цвет округляется
// до ближайшего из случайного набора, у каждой страницы своего. Одинаковый цвет всегда округляется одинаково,
// поэтому рисовать заново, сдвигать и усреднять бесполезно, а повторная обработка ничего не портит.
// На ровной заливке у части точек меняется только младший бит: глазом не видно.
(globalThis.vlessGuards ??= []).push([(seed) => {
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

  /* --- Искажение --- */

  const mix = (h) => { h = Math.imul(h ^ h >>> 15, 0x2c1b3c6d); return (h ^ h >>> 13) >>> 0; };

  // Таблица округления: случайные отметки через каждые from…from+spread-1 оттенков. Чёрный и белый остаются собой.
  function rounding(salt, from, spread) {
    const marks = [0];
    for (let i = 1, at = 0; (at += from + mix(seed + salt * 977 + i * 7919) % spread) < 255; i++) marks.push(at);
    marks.push(255);
    let near = 0;
    return Uint8Array.from({ length: 256 }, (_, value) => {
      while (near < marks.length - 1 && marks[near + 1] - value <= value - marks[near]) near++;
      return marks[near];
    });
  }
  const coarse = [0, 1, 2, 3].map((channel) => rounding(channel, 6, 7));
  const fine = [4, 5, 6, 7].map((channel) => rounding(channel, 2, 3));

  // Цвета заливок отдаются точно: по ним сайты узнают, например, что значит «teal». Но только первые 32:
  // иначе рисунок можно было бы увеличить и прочитать оттенки краёв по одному.
  const exact = new Set();
  function isExact(color) {
    const key = color >>> 1 & 0x7f7f7f7f; // без младшего бита, его меняем сами
    return exact.has(key) || exact.size < 32 && !!exact.add(key);
  }

  const differ = (a, b) => (a === b ? 0 : Math.max(Math.abs((a & 255) - (b & 255)), Math.abs((a >>> 8 & 255) - (b >>> 8 & 255)),
    Math.abs((a >>> 16 & 255) - (b >>> 16 & 255)), Math.abs((a >>> 24) - (b >>> 24))));

  // data: точки прямоугольника со стороной width, его угол на холсте в точке left, top.
  function addNoise(data, left, top, width) {
    const height = data.length / 4 / width;
    const source = new Uint32Array(data.slice().buffer);
    for (let y = 0, at = 0; y < height; y++) {
      for (let x = 0; x < width; x++, at++) {
        const color = source[at];
        if (!(color >>> 24)) continue; // прозрачная точка
        const edge = Math.max(x ? differ(color, source[at - 1]) : 0, x < width - 1 ? differ(color, source[at + 1]) : 0,
          y ? differ(color, source[at - width]) : 0, y < height - 1 ? differ(color, source[at + width]) : 0);
        const i = at * 4;
        if (edge < 8 && isExact(color)) {
          const h = mix(seed ^ Math.imul(left + x, 0x9e3779b1) ^ Math.imul(top + y, 0x85ebca6b));
          const channel = i + (h >>> 4) % 3;
          if (!(h & 7)) data[channel] = data[channel] & 254 | h >>> 9 & 1;
          continue;
        }
        const tables = edge < 8 ? fine : coarse;
        for (let channel = 0; channel < 4; channel++) data[i + channel] = tables[channel][data[i + channel]];
      }
    }
  }

  /* --- Холст --- */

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

  // Край рисунка виден только вместе с соседними точками, поэтому читаем на точку шире и вырезаем нужное.
  const NativeImage = ImageData;
  function readNoisy(target, ctx, args) {
    const [left, top, width, height] = args.slice(0, 4).map((value) => value | 0);
    const from = [Math.min(left, left + width), Math.min(top, top + height)], size = [Math.abs(width), Math.abs(height)];
    const start = from.map((value) => Math.max(0, value - 1));
    const end = [ctx.canvas.width, ctx.canvas.height].map((value, i) => Math.min(value, from[i] + size[i] + 1));
    if (!size[0] || !size[1] || end[0] <= start[0] || end[1] <= start[1]) return apply(target, ctx, args);
    const wide = apply(target, ctx, [...start, end[0] - start[0], end[1] - start[1], ...args.slice(4)]);
    const exact8 = wide.data instanceof Uint8ClampedArray; // точки могут быть и дробными числами
    const data = exact8 ? wide.data : Uint8ClampedArray.from(wide.data, (value) => value * 255);
    addNoise(data, start[0], start[1], wide.width);
    const image = exact8 ? new NativeImage(...size, { colorSpace: wide.colorSpace }) : apply(target, ctx, args);
    const x = Math.max(from[0], start[0]), columns = Math.min(from[0] + size[0], end[0]) - x;
    for (let y = Math.max(from[1], start[1]); y < Math.min(from[1] + size[1], end[1]); y++) {
      const at = ((y - start[1]) * wide.width + x - start[0]) * 4;
      const line = data.subarray(at, at + columns * 4);
      image.data.set(exact8 ? line : Array.from(line, (value) => value / 255), ((y - from[1]) * size[0] + x - from[0]) * 4);
    }
    return image;
  }
  for (const proto of page2d ? [page2d, off2d] : [off2d]) {
    wrap(proto, "getImageData", (target, self, args) => {
      let image;
      try { image = readNoisy(target, self, args); } catch { /* ошибку покажет сам браузер */ }
      return image ?? apply(target, self, args);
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
}, globalThis.vlessSeed]);
