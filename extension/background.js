const HOST = "com.vless_ext.host";

// Используют функции этого файла. Для Firefox build.py собирает всё в один файл,
// а proxy.js и rules.js берёт из папки firefox.
importScripts("guards/zones.js", "link.js", "servers.js", "proxy.js", "blocker.js", "rules.js", "guard.js", "shorts.js", "stats.js",
  "i18n.js", "notices.js", "notify.js", "health.js", "updates.js");

let port = null;        // соединение с приложением
let session = null;     // { port, user, password, name }
let pending = null;     // идущее подключение
let cancelled = false;  // его прервал пользователь
let seq = 0;
const waiting = new Map();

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
  port.onDisconnect.addListener(({ error }) => {
    const text = (chrome.runtime.lastError ?? error)?.message; // error только в Firefox
    const reason = /not found|no such native/i.test(text) ? fail("host_missing")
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

// WebRTC может раскрыть настоящий IP. При включённом VPN закрыт всегда,
// без него по переключателю на вкладке «Безопасность».
async function applyWebRtc(wanted) {
  const { enabled, guard } = await chrome.storage.local.get(["enabled", "guard"]);
  const policy = chrome.privacy.network.webRTCIPHandlingPolicy;
  if (enabled || (wanted ?? guard?.webrtc)) await policy.set({ value: WEBRTC_CLOSED });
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
      const { keepLog = false } = await chrome.storage.local.get("keepLog");
      const reply = await ask({ cmd: "start", link: server.link, log: keepLog });
      if (reply.type !== "started") throw fail(reply.code, { detail: reply.detail });
      stopIfCancelled();
      session = reply;
      await prepareProxy();
      stopIfCancelled();
      if (!session) return; // Xray упал, об этом уже сообщено
      await applyProxy();
      await applyWebRtc();
      if (await proxyTaken()) throw fail("proxy_taken");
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
  await clearProxy();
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

// Журнал пишет приложение. Выключенный оно прекращает вести сразу и стирает.
async function setLog(keep) {
  await chrome.storage.local.set({ keepLog: keep });
  if (keep && !session) return; // начнётся при следующем подключении
  const reply = await ask({ cmd: "log", keep }).catch((e) => {
    if (e.info?.key !== "host_missing") throw e; // без приложения нет и журнала
  });
  await closeHostIfIdle();
  if (reply?.type === "error") throw fail(reply.code, { detail: reply.detail });
}

chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  if (msg.cmd === "setLog") {
    setLog(msg.keep).then(() => reply({ ok: true }), (e) => reply({ error: describe(e) }));
    return true;
  }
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

// После перезапуска браузера или фонового процесса восстанавливаем соединение.
// Пустой onStartup нужен, чтобы браузер разбудил фоновый процесс при запуске.
chrome.runtime.onStartup.addListener(() => {});
const started = chrome.storage.local.get("enabled").then(({ enabled }) => {
  if (enabled) connect(); // не ждём: started значит только, что подключение началось
});
