// Последний в наборе подмен: включает их на странице и переносит в её фоновые потоки.
// Каждая подмена лежит в vlessGuards как [функция, её аргумент, только ли для страницы].
(() => {
  const guards = globalThis.vlessGuards;
  delete globalThis.vlessGuards;
  delete globalThis.vlessSeed;

  // Работает и на странице, и внутри потоков: туда вставляется текстом, поэтому пользуется
  // только тем, что объявлено внутри. sources: тексты подмен, которые нужны в потоке.
  function spread(sources) {
    if (!globalThis.Worker && !globalThis.SharedWorker) return; // такой поток новых не создаёт
    const { apply, construct } = Reflect;
    const { createObjectURL } = URL;
    const NativeBlob = Blob, Request = XMLHttpRequest, later = setTimeout;
    const code = [...sources, `(${spread})(${JSON.stringify(sources)});`, ""].join("\n");
    const wrap = (object, name, handler) => { object[name] = new Proxy(object[name], handler); };

    const blobs = new Map(); // адрес blob: -> { blob, url: адрес того же кода с подменой }
    wrap(URL, "createObjectURL", { apply(target, self, args) {
      const url = apply(target, self, args);
      if (args[0] instanceof NativeBlob) blobs.set(url, { blob: args[0] });
      return url;
    } });
    wrap(URL, "revokeObjectURL", { apply(target, self, args) {
      const own = blobs.get(String(args[0]))?.url;
      blobs.delete(String(args[0]));
      if (own) later(() => apply(target, URL, [own]), 60000); // поток мог ещё не загрузиться
      return apply(target, self, args);
    } });

    // Адрес создан в другом фрейме: читаем содержимое сразу, пока его не отозвали.
    function readBlob(url) {
      const request = new Request();
      request.open("GET", url, false);
      request.send();
      return { blob: new NativeBlob([request.responseText], { type: request.getResponseHeader("content-type") ?? "" }) };
    }
    function inBase64(text) {
      const bytes = new TextEncoder().encode(text);
      let binary = "";
      for (const byte of bytes) binary += String.fromCharCode(byte);
      return btoa(binary.padEnd(Math.ceil(binary.length / 3) * 3)); // кратно трём: код потока дописывается следом
    }
    function guarded(url) {
      if (/^blob:/i.test(url)) {
        const entry = blobs.get(url) ?? readBlob(url);
        return entry.url ??= apply(createObjectURL, URL, [new NativeBlob([code, entry.blob], { type: entry.blob.type })]);
      }
      const [, type, base64, body] = url.match(/^data:([^,]*?)(;\s*base64\s*)?,([^]*)$/i) ?? [];
      if (body === undefined) return ""; // файл сайта: в Firefox подмену добавляет rules.js
      return base64 ? `data:${type};base64,${inBase64(code)}${body}` : `data:${type},${encodeURIComponent(code)}${body}`;
    }

    // Строгие сайты (Trusted Types) принимают только адреса, одобренные их же правилом. Запоминаем, каким.
    const policies = new WeakMap();
    const approve = globalThis.TrustedTypePolicy?.prototype.createScriptURL;
    if (approve) wrap(TrustedTypePolicy.prototype, "createScriptURL", { apply(target, self, args) {
      const url = apply(target, self, args);
      policies.set(url, self);
      return url;
    } });

    for (const name of ["Worker", "SharedWorker"]) {
      if (!globalThis[name]) continue;
      wrap(globalThis, name, { construct(target, args, type) {
        try {
          const url = guarded(String(args[0]).trim());
          const policy = policies.get(args[0]);
          if (url) return construct(target, [policy ? apply(approve, policy, [url]) : url, ...args.slice(1)], type);
        } catch { /* не вышло: поток запускается как есть */ }
        return construct(target, args, type);
      } });
      globalThis[name].prototype.constructor = globalThis[name];
    }
  }

  const sources = guards.filter(([, , pageOnly]) => !pageOnly).map(([run, value]) => `(${run})(${JSON.stringify(value) ?? ""});`);
  for (const [run, value] of guards) run(value);
  if (sources.length) spread(sources);
})();
