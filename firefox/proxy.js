// Прокси в Firefox: браузер спрашивает о каждом запросе отдельно, настройки прокси не меняются.
// Любая ошибка здесь должна давать нерабочий прокси: при исключении Firefox молча пошёл бы напрямую.
const WEBRTC_CLOSED = "proxy_only";
const NOWHERE = { type: "socks", host: "127.0.0.1", port: 1, proxyDNS: true };
const DIRECT = { type: "direct" };

// { on, mode, sites }: on значит, что без сервера сайты закрыты.
let route = null;
async function readRoute(on) {
  const { mode = "all", sites, direct } = await chrome.storage.local.get(["mode", "sites", "direct"]);
  return { on, mode, sites: parseSites(mode === "list" ? sites : mode === "except" ? direct : "") };
}
// После перезапуска VPN считается включённым, ещё пока подключается.
const routeReady = (async () => {
  const { enabled } = await chrome.storage.local.get("enabled");
  const saved = await readRoute(!!enabled);
  route ??= saved;
})();

const isLocal = (host) => !/[.:]/.test(host) || host.endsWith(".localhost") || /^\[(::1|fe[89ab].:.*)\]$/.test(host)
  || (/^[\d.]+$/.test(host) && /^(127|10|192\.168|169\.254|172\.(1[6-9]|2\d|3[01]))\./.test(host));

function goesDirect(host) {
  const listed = route.sites.some((site) => host === site || host.endsWith("." + site));
  return route.mode === "list" ? !listed : listed || isLocal(host);
}

async function chooseProxy({ url }) {
  try {
    if (!route) await routeReady;
    if (!route.on) return undefined; // VPN выключен: работают обычные настройки Firefox
    if (goesDirect(new URL(url).hostname)) return DIRECT;
    if (!session) {
      await started;
      await pending;
    }
    // Пока ждали, VPN могли выключить.
    if (!route.on) return undefined;
    if (!session) return NOWHERE;
    return { type: "socks", host: "127.0.0.1", port: session.port, username: session.user, password: session.password, proxyDNS: true };
  } catch {
    return NOWHERE;
  }
}
chrome.proxy.onRequest.addListener(chooseProxy, { urls: ["<all_urls>"] });

// Пользователь может отобрать у расширения доступ к сайтам. Тогда Firefox о запросах не спрашивает,
// и включённый VPN был бы обманом.
async function prepareProxy() {
  const problem = !await chrome.permissions.contains({ origins: ["<all_urls>"] }) ? "no_access" : !session.socks ? "app_old" : "";
  if (!problem) return;
  await chrome.storage.local.set({ enabled: false });
  await clearProxy();
  closeHost();
  throw fail(problem);
}

async function applyProxy() {
  route = await readRoute(true);
  // Иначе Firefox заранее узнаёт адреса сайтов из ссылок на странице, минуя VPN.
  await chrome.privacy.network.networkPredictionEnabled.set({ value: false });
}

async function clearProxy() {
  route = await readRoute(false);
  await chrome.privacy.network.networkPredictionEnabled.clear({});
}

const proxyTaken = async () => false;
