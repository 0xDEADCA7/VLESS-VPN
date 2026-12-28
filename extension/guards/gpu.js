// Вместо настоящей видеокарты сайты видят распространённую модель, класс процессора не сообщается,
// а метку в кэше видеокарты другой сайт не прочитает.
(globalThis.vlessGuards ??= []).push([(site) => {
  const { apply } = Reflect;
  const VENDOR = 0x9245, RENDERER = 0x9246; // WEBGL_debug_renderer_info
  const windows = navigator.platform.startsWith("Win");
  const mac = navigator.platform.startsWith("Mac");
  const answers = {
    [VENDOR]: mac ? "Google Inc. (Apple)" : "Google Inc. (Intel)",
    [RENDERER]: windows ? "ANGLE (Intel, Intel(R) UHD Graphics 630 (0x00003E92) Direct3D11 vs_5_0 ps_5_0, D3D11)"
      : mac ? "ANGLE (Apple, ANGLE Metal Renderer: Apple M1, Unspecified Version)"
        : "ANGLE (Intel, Mesa Intel(R) UHD Graphics 630 (CFL GT2), OpenGL 4.6)",
  };
  if (navigator.userAgent.includes("Firefox/")) {
    // Firefox называет не саму видеокарту, а похожую из короткого списка.
    answers[RENDERER] = windows ? "ANGLE (Intel, Intel(R) HD Graphics 400 Direct3D11 vs_5_0 ps_5_0), or similar"
      : mac ? "Apple M1, or similar" : "Intel(R) HD Graphics 400, or similar";
    answers[VENDOR] = mac ? "Apple" : windows ? "Google Inc. (Intel)" : "Intel";
    answers[0x1F01] = answers[RENDERER]; // обычный RENDERER у Firefox отвечает то же самое
  }
  for (const GL of [globalThis.WebGLRenderingContext, globalThis.WebGL2RenderingContext]) {
    if (!GL) continue;
    GL.prototype.getParameter = new Proxy(GL.prototype.getParameter, {
      apply: (target, self, args) => {
        const value = apply(target, self, args);
        return typeof value === "string" && answers[args[0]] || value;
      },
    });
  }
  // WebGPU и сам браузер иногда отвечает пустыми строками, это обычный ответ.
  const info = globalThis.GPUAdapterInfo?.prototype;
  for (const name of info ? ["vendor", "architecture", "device", "description"] : []) {
    const property = Object.getOwnPropertyDescriptor(info, name);
    if (property?.get) {
      Object.defineProperty(info, name, { ...property, get: new Proxy(property.get, {
        apply: (target, self, args) => { apply(target, self, args); return ""; },
      }) });
    }
  }

  // Класс процессора от 1 до 4. Ноль по стандарту значит «неизвестно».
  const nav = (globalThis.Navigator ?? globalThis.WorkerNavigator)?.prototype;
  const tier = nav && Object.getOwnPropertyDescriptor(nav, "cpuPerformance");
  if (tier?.get) {
    Object.defineProperty(nav, "cpuPerformance", { ...tier, get: new Proxy(tier.get, {
      apply: (target, self, args) => { apply(target, self, args); return 0; },
    }) });
  }

  /* --- Метки в кэше видеокарты --- */

  // Собранные шейдеры браузер и драйвер хранят в общем для всех сайтов кэше. Сайт собирает шейдер, а другой по скорости
  // сборки узнаёт, что его уже собирали. Поэтому в каждый шейдер дописывается строка, своя для сайта и для дня:
  // кэш работает как обычно, но не совпадает у разных сайтов. На рисунок она не влияет: условие никогда не выполняется.
  let number = 7;
  for (const char of site + "|" + Math.floor(Date.now() / 864e5)) number = Math.imul(number ^ char.charCodeAt(0), 16777619);
  const mark = `-${1000 + (number >>> 0) % 4000000}.0`;
  const sources = new WeakMap(); // шейдер -> текст, который дала страница

  function marked(text, vertex) {
    const code = text.replace(/\/\*[^]*?\*\/|\/\/.*/g, "");
    if (code.includes("main_0") || !/\bvoid\s+main\s*\(/.test(code)) return text;
    let line = `if (gl_Position.w == ${mark}) gl_Position.x += 1.0;`;
    if (!vertex) {
      let output = ["gl_FragColor", "gl_FragData"].filter((name) => new RegExp(`\\b${name}\\b`).test(code));
      if (/^\s*#version\s+300/.test(code)) {
        const found = code.match(/^[ \t]*(?:layout\s*\([^)]*\)\s*)?out\s+(?:(?:lowp|mediump|highp)\s+)?vec[234]\s+(\w+)\s*;/m);
        const above = found ? code.slice(0, found.index) : "";
        const open = (above.match(/^\s*#\s*if/gm) ?? []).length - (above.match(/^\s*#\s*endif/gm) ?? []).length;
        output = found && !open ? [found[1]] : []; // внутри #if переменной может и не быть
      }
      if (output.length !== 1) return text;
      line = `if (gl_FragCoord.x < ${mark}) ${output[0]}${output[0] === "gl_FragData" ? "[0]" : ""}.x += 1.0;`;
    }
    return `${text.replace(/\bvoid(\s+)main(\s*\()/g, "void$1main_0$2")}\nvoid main() { main_0(); ${line} }\n`;
  }

  for (const GL of [globalThis.WebGLRenderingContext, globalThis.WebGL2RenderingContext]) {
    if (!GL) continue;
    const { getShaderParameter } = GL.prototype;
    GL.prototype.shaderSource = new Proxy(GL.prototype.shaderSource, {
      apply: (target, self, args) => {
        const [shader, text] = args;
        try {
          const own = String(text), changed = marked(own, apply(getShaderParameter, self, [shader, 0x8B4F]) === 0x8B31); // SHADER_TYPE, VERTEX_SHADER
          const result = apply(target, self, [shader, changed]);
          sources.set(shader, own);
          return result;
        } catch { return apply(target, self, args); } // ошибку покажет сам браузер
      },
    });
    GL.prototype.getShaderSource = new Proxy(GL.prototype.getShaderSource, {
      apply: (target, self, args) => {
        const text = apply(target, self, args);
        return text && sources.get(args[0]) || text;
      },
    });
  }
}, (() => {
  // Сайт в адресной строке и сайт самой страницы: иначе рекламная рамка читала бы одну метку на всех сайтах.
  const { ancestorOrigins } = globalThis.location ?? {};
  let top = ancestorOrigins?.[ancestorOrigins.length - 1] ?? "";
  if (!top && globalThis.parent && parent !== globalThis) {
    try { top = globalThis.top.location.origin; } catch { top = document.referrer.split("/").slice(0, 3).join("/"); }
  }
  return `${top || globalThis.origin}|${globalThis.origin}`;
})()]);
