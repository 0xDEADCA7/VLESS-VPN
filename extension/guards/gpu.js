// Вместо настоящей видеокарты сайты видят распространённую модель.
(globalThis.vlessGuards ??= []).push([() => {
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
}]);
