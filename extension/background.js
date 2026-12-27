const HOST = "com.vless_ext.host";
const LOCAL = ["<local>", "localhost", "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"];

importScripts("guards/zones.js", "link.js", "servers.js", "blocker.js", "guard.js", "stats.js",
  "i18n.js", "notices.js", "notify.js", "health.js", "updates.js"); // используют функции этого файла

let port = null;        // соединение с приложением
let session = null;     // { port, user, password, name }
let pending = null;     // идущее подключение
let cancelled = false;  // его прервал пользователь
let seq = 0;
const waiting = new Map();
const tried = new Set();

// Ошибка с ключом сообщения: перевод подставляет окно (i18n.js).
function fail(key, args) {
  return Object.assign(new Error(key), { info: { key, args } });
}
// Сервер не ответил; приложение может назвать вероятную причину.
const noAnswer = (reply) => fail(reply.code ?? "no_answer", { error: reply.error });
const answered = (reply, ms) =>
  ({ key: reply.bypass ? "answered_bypass" : reply.insecure ? "answered_insecure" : "answered", args: { ms } });
const describe = (e) => e.info ?? { key: "raw", args: { detail: e.message } };

async function setStatus(state, message = null) {
  await chrome.storage.session.set({ status: { state, message } });
  const badge = { on: ["ON", "#1a7f37"], error: ["!", "#cf222e"], busy: ["…", "#9a6700"] }[state];
  await chrome.action.setBadgeText({ text: badge ? badge[0] : "" });
  if (badge) await chrome.action.setBadgeBackgroundColor({ color: badge[1] });
}

function openHost() {
  if (port) return;
  port = chrome.runtime.connectNative(HOST);
  port.onMessage.addListener((msg) => {
    if (msg.type === "exited") {
      session = null;
      setStatus("error", { key: "core_exited", args: { detail: msg.detail } });
      return;
    }
    waiting.get(msg.seq)?.resolve(msg);
    waiting.delete(msg.seq);
  });
  port.onDisconnect.addListener(() => {
    const text = chrome.runtime.lastError?.message;
    const reason = /not found/i.test(text) ? fail("host_missing")
      : !text || /has exited/i.test(text) ? fail("host_gone") : new Error(text);
    forgetHost(reason);
    // Прокси намеренно не снимается: трафик не должен уйти напрямую незаметно.
    chrome.storage.local.get("enabled").then(({ enabled }) => {
      if (enabled) setStatus("error", describe(reason));
    });
  });
}

function forgetHost(reason) {
  port = null;
  session = null;
  for (const w of waiting.values()) w.reject(reason);
  waiting.clear();
}

function closeHost() {
  port?.disconnect(); // приложение увидит конец ввода и остановит Xray
  forgetHost(fail("host_gone"));
}

// После проверки серверов приложение не нужно, если VPN выключен.
async function closeHostIfIdle() {
  const { enabled } = await chrome.storage.local.get("enabled");
  if (!enabled && !pending && !waiting.size) closeHost();
}

function ask(message) {
  openHost();
  return new Promise((resolve, reject) => {
    const id = ++seq;
    waiting.set(id, { resolve, reject });
    port.postMessage({ ...message, seq: id });
  });
}

function parseSites(text) {
  return (text || "")
    .split(/[\s,]+/)
    .map((s) => s.trim().toLowerCase())
    .filter(Boolean)
    .map((s) => {
      try {
        return new URL(s.includes("://") ? s : "http://" + s.replace(/^\*\./, "")).hostname.replace(/^www\./, "");
      } catch {
        return "";
      }
    })
    .filter(Boolean);
}

// У IP-адресов и имён без точки поддоменов нет.
const withSubdomains = (site) => (/^[\d.]+$|^\[|^[^.]+$/.test(site) ? [site] : [site, "*." + site]);

// Браузер запоминает пароль прокси после первого удачного ответа. Поэтому первый запрос через
// новый прокси делаем сами, а остальные пока не пускаем. Иначе запрос, о котором браузер
// расширению не сообщил, показал бы пользователю окно «Войти» с именем и паролем.
const FIRST = "vless-ext.invalid"; // на этот адрес отвечает сам Xray, см. build_config в links.py
async function teachPassword() {
  const current = session;
  const { levelOfControl } = await chrome.proxy.settings.get({});
  // При смене сервера напрямую ничего уйти не должно, при включении всё и так шло напрямую.
  const rest = levelOfControl === "controlled_by_this_extension" ? "PROXY 127.0.0.1:1" : "DIRECT";
  const data = `function FindProxyForURL(url, host) { return host === "${FIRST}" ? "PROXY 127.0.0.1:${current.port}" : "${rest}"; }`;
  await chrome.proxy.settings.set({ value: { mode: "pac_script", pacScript: { mandatory: true, data } }, scope: "regular" });
  // Новые настройки доходят до сети не мгновенно.
  for (let i = 0; i < 20 && session === current && !current.learned; i++) {
    const request = fetch(`http://${FIRST}/`, { mode: "no-cors", cache: "no-store", signal: AbortSignal.timeout(2000) }).catch(() => {});
    // Ответа ждать не нужно, хватит того, что браузер получил пароль.
    const passed = new Promise((done) => { current.onLearned = () => setTimeout(done, 150); });
    await Promise.race([request, passed]);
    if (!current.learned) await new Promise((done) => setTimeout(done, 50));
  }
}

// mode: "all" все сайты через VPN, "list" только sites, "except" все, кроме direct.
async function applyProxy() {
  const { mode = "all", sites, direct } = await chrome.storage.local.get(["mode", "sites", "direct"]);
  let value;
  if (mode === "list") {
    const list = JSON.stringify(parseSites(sites));
    value = {
      mode: "pac_script",
      pacScript: {
        mandatory: true,
        data: `function FindProxyForURL(url, host) {
          var list = ${list};
          host = host.toLowerCase();
          for (var i = 0; i < list.length; i++) {
            if (host === list[i] || dnsDomainIs(host, "." + list[i])) return "PROXY 127.0.0.1:${session.port}";
          }
          return "DIRECT";
        }`,
      },
    };
  } else {
    value = {
      mode: "fixed_servers",
      rules: {
        singleProxy: { scheme: "http", host: "127.0.0.1", port: session.port },
        bypassList: mode === "except" ? [...LOCAL, ...parseSites(direct).flatMap(withSubdomains)] : LOCAL,
      },
    };
  }
  await chrome.proxy.settings.set({ value, scope: "regular" });
  await applyWebRtc();
}

// WebRTC может раскрыть настоящий IP. При включённом VPN закрыт всегда,
// без него по переключателю на вкладке «Безопасность».
async function applyWebRtc(wanted) {
  const { enabled, guard } = await chrome.storage.local.get(["enabled", "guard"]);
  const policy = chrome.privacy.network.webRTCIPHandlingPolicy;
  if (enabled || (wanted ?? guard?.webrtc)) await policy.set({ value: "disable_non_proxied_udp" });
  else await policy.clear({});
}

// Прерывает идущее подключение, не дожидаясь ответа сервера.
async function cancelConnect() {
  if (!pending) return;
  cancelled = true;
  closeHost();
  await pending;
}

function connect() {
  pending ??= (async () => {
    const stopIfCancelled = () => { if (cancelled) throw fail("host_gone"); };
    try {
      cancelled = false;
      session = null;
      const server = await selectedServer();
      if (!server) throw fail("no_server");
      await setStatus("busy");
      stopIfCancelled();
      const reply = await ask({ cmd: "start", link: server.link });
      if (reply.type !== "started") throw fail(reply.code, { detail: reply.detail });
      stopIfCancelled();
      session = reply;
      await teachPassword();
      stopIfCancelled();
      if (!session) return; // Xray упал, об этом уже сообщено
      await applyProxy();
      const { levelOfControl } = await chrome.proxy.settings.get({});
      if (levelOfControl !== "controlled_by_this_extension") {
        throw fail("proxy_taken");
      }
      stopIfCancelled();
      const test = await ask({ cmd: "check" });
      await patchServer(server.id, test.ok
        ? { ms: test.ms, error: null } : { ms: null, error: noAnswer(test).info });
      if (!test.ok) throw noAnswer(test);
      await setStatus("on", answered(reply, test.ms));
    } catch (e) {
      if (!cancelled) await setStatus("error", describe(e));
    } finally {
      pending = null;
    }
  })();
  return pending;
}

async function disconnect() {
  await chrome.storage.local.set({ enabled: false });
  await cancelConnect();
  await chrome.proxy.settings.clear({ scope: "regular" });
  await applyWebRtc();
  closeHost();
  await setStatus("off");
}

async function setSites({ mode, sites = "", direct = "" }) {
  const used = { list: sites, except: direct }[mode];
  if (used !== undefined && !parseSites(used).length) throw fail("no_sites");
  await chrome.storage.local.set({ mode, sites, direct });
  if (session) await applyProxy(); // VPN включён: новые правила действуют сразу
}

chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  if (!["on", "off", "setSites"].includes(msg.cmd)) return; // остальное в servers.js и blocker.js
  const run = async () => {
    if (msg.cmd === "on") {
      const { enabled: wasOn } = await chrome.storage.local.get("enabled");
      await chrome.storage.local.set({ enabled: true });
      await connect();
      if (!session && !wasOn && !cancelled) {
        // До прокси дело не дошло: честно сообщаем, что VPN не включён.
        const { status } = await chrome.storage.session.get("status");
        await disconnect();
        await setStatus("error", { key: "not_enabled", args: { reason: status.message } });
      }
    } else if (msg.cmd === "off") {
      await disconnect();
    }
  };
  if (msg.cmd === "setSites") {
    setSites(msg).then(() => reply({ ok: true }), (e) => reply({ error: describe(e) }));
    return true;
  }
  run().then(() => reply({ ok: true }), (e) => setStatus("error", describe(e)).then(() => reply({ error: describe(e) })));
  return true;
});

function onProxyAuth(details, done) {
  const answer = async () => {
    if (!details.isProxy || details.challenger.host !== "127.0.0.1") return {};
    if (session?.port !== details.challenger.port) await pending;
    if (!session || details.challenger.port !== session.port) return { cancel: true };
    if (tried.has(details.requestId)) return { cancel: true };
    tried.add(details.requestId);
    session.learned = true;
    session.onLearned?.();
    return { authCredentials: { username: session.user, password: session.password } };
  };
  answer().then(done);
}
chrome.webRequest.onAuthRequired.addListener(onProxyAuth, { urls: ["<all_urls>"] }, ["asyncBlocking"]);

const forget = (d) => tried.delete(d.requestId);
chrome.webRequest.onCompleted.addListener(forget, { urls: ["<all_urls>"] });
chrome.webRequest.onErrorOccurred.addListener(forget, { urls: ["<all_urls>"] });

// После перезапуска браузера или фонового процесса восстанавливаем соединение.
// Пустой onStartup нужен, чтобы браузер разбудил фоновый процесс при запуске.
chrome.runtime.onStartup.addListener(() => {});
chrome.storage.local.get("enabled").then(({ enabled }) => {
  if (enabled) connect();
});
