// Находит майнер по поведению: разговор с пулом, задания на добычу для фоновых потоков
// и модули WebAssembly с алгоритмами добычи. Останавливает только этот поток или соединение.
// Нагрузка на процессор не считается признаком: игры и видеоредакторы грузят его так же.
(() => {
  // Работает и на странице, и внутри её фоновых потоков: туда эта функция вставляется текстом,
  // поэтому пользуется только тем, что объявлено внутри неё.
  function guard(mark, found, inspect) {
    const { apply, construct } = Reflect;
    const { parse } = JSON;
    const later = setTimeout;
    const add = EventTarget.prototype.addEventListener;
    const hide = Event.prototype.stopImmediatePropagation;
    const dataOf = Object.getOwnPropertyDescriptor(MessageEvent.prototype, "data").get;
    const decoder = new TextDecoder();
    const decode = decoder.decode;
    const post = globalThis.postMessage;
    found ??= () => apply(post, globalThis, [{ [mark]: 1 }]); // из потока сообщаем странице

    const wrap = (object, name, handler) => { object[name] = new Proxy(object[name], handler); };
    const wrapClass = (name, construct) => {
      wrap(globalThis, name, { construct });
      globalThis[name].prototype.constructor = globalThis[name];
    };

    /* --- Язык майнеров: Stratum и протокол CoinHive --- */

    const filled = (...values) => values.every((v) => v !== undefined && v !== null && v !== "");
    function isTask(value) {
      if (!value || typeof value !== "object") return false;
      const { method, type, params, result, job, data } = value;
      if (typeof method === "string" && /^mining\.(subscribe|authorize|submit|notify|set_difficulty)$/.test(method)) return true;
      if (type === "auth" && params?.site_key && (params.type === "anonymous" || "goal" in params)) return true;
      return [value, params, result, result?.job, job, data].some((o) => o && typeof o === "object"
        && filled(o.job_id) && (filled(o.blob, o.target) || filled(o.nonce, o.result)));
    }
    function isMining(message) {
      try {
        let text = message;
        if (message instanceof ArrayBuffer || ArrayBuffer.isView(message)) {
          if (message.byteLength > 20000) return false;
          text = apply(decode, decoder, [message]);
        }
        if (typeof text !== "string") return isTask(message);
        if (text.length > 20000 || !/job_id|"mining\.|site_key/.test(text)) return false;
        return text.trim().split("\n").some((line) => isTask(parse(line)));
      } catch { return false; } // не JSON
    }

    // Слушаем раньше самой страницы: задание до неё не дойдёт.
    const screen = (target, stop) => apply(add, target, ["message", (event) => {
      const data = apply(dataOf, event, []);
      if (!(data && typeof data === "object" && mark in data) && !isMining(data)) return;
      apply(hide, event, []);
      stop(target);
    }]);
    const screenSent = (proto, name, stop) => wrap(proto, name, { apply(target, self, args) {
      if (!isMining(args[0])) return apply(target, self, args);
      stop(self);
    } });

    /* --- Соединения --- */

    const { close } = WebSocket.prototype;
    const hangUp = (socket) => { found(); apply(close, socket, []); };
    wrapClass("WebSocket", (target, args, type) => {
      const socket = construct(target, args, type);
      screen(socket, hangUp);
      return socket;
    });
    screenSent(WebSocket.prototype, "send", hangUp);

    /* --- Фоновые потоки --- */

    if (globalThis.Worker) {
      const { terminate } = Worker.prototype;
      const kill = (worker) => { found(); apply(terminate, worker, []); };
      const { createObjectURL, revokeObjectURL } = URL;
      const blobs = new Map(); // адрес blob: -> содержимое
      wrap(URL, "createObjectURL", { apply(target, self, args) {
        const url = apply(target, self, args);
        if (args[0] instanceof Blob) blobs.set(url, args[0]);
        return url;
      } });
      wrap(URL, "revokeObjectURL", { apply(target, self, args) {
        blobs.delete(String(args[0]));
        return apply(target, self, args);
      } });

      wrapClass("Worker", (target, args, type) => {
        const blob = blobs.get(String(args[0]));
        let worker;
        if (blob) {
          const url = apply(createObjectURL, URL, [new Blob([`(${guard})(${JSON.stringify(mark)});`, blob], { type: blob.type })]);
          // Сайт со строгими правилами (Trusted Types) наш адрес не примет, тогда поток запускается как есть.
          try { worker = construct(target, [url, ...args.slice(1)], type); } catch { /* ниже */ }
          later(() => apply(revokeObjectURL, URL, [url]), 60000);
        }
        worker ??= construct(target, args, type);
        screen(worker, kill);
        if (!blob) inspect?.(String(args[0]), () => kill(worker));
        return worker;
      });
      screenSent(Worker.prototype, "postMessage", kill);
    }

    /* --- WebAssembly --- */

    if (globalThis.WebAssembly) {
      const { Module, CompileError } = WebAssembly;
      const { exports, imports } = Module;
      const { then } = Promise.prototype;
      const check = (module) => {
        const names = [...exports(module), ...imports(module)].map((item) => item.name).join(" ");
        if (!/cryptonight|randomx_|yespower|yescrypt|ghostrider|coinhive|crypto_?loot/i.test(names)) return;
        found();
        throw new CompileError("Mining is blocked");
      };
      for (const name of ["compile", "compileStreaming", "instantiate", "instantiateStreaming"]) {
        if (WebAssembly[name]) wrap(WebAssembly, name, { apply: (target, self, args) => apply(then, apply(target, self, args), [(result) => {
          const module = result instanceof Module ? result : result.module; // у готового модуля его нет, он уже проверен
          if (module) check(module);
          return result;
        }]) });
      }
      wrap(WebAssembly, "Module", { construct(target, args, type) {
        const module = construct(target, args, type);
        check(module);
        return module;
      } });
      Module.prototype.constructor = WebAssembly.Module;
    }
  }

  /* --- Связь с расширением через relay.js --- */

  const { apply } = Reflect;
  const page = document;
  const dispatch = EventTarget.prototype.dispatchEvent;
  const NativeEvent = CustomEvent;
  const waiting = new Map(); // потоки, чей файл сейчас проверяет relay.js
  let channel = "", told = false, last = 0;
  page.addEventListener("vless-name", (e) => {
    channel = e.detail;
    e.preventDefault();
    page.addEventListener(channel + "-stop", ({ detail }) => {
      const [id, bad] = detail.split(" ");
      if (bad === "1") waiting.get(+id)?.();
      waiting.delete(+id);
    });
  }, { once: true });
  const send = (detail) => { if (channel) apply(dispatch, page, [new NativeEvent(channel, { detail })]); };

  guard("vless-" + crypto.getRandomValues(new Uint32Array(4)).join("-"), () => {
    if (told) return;
    told = true;
    send("miner");
  }, (url, stop) => {
    const { href, origin } = new URL(url, page.baseURI);
    if (!channel || origin !== location.origin || !href.startsWith("http")) return;
    waiting.set(++last, stop);
    send(`check ${last} ${href}`);
  });
})();
