// Правила сети в Firefox: расширение само решает судьбу каждого запроса.
// declarativeNetRequest здесь тоже есть, но не сообщает, что он заблокировал, и статистики бы не было.
const lists = {};        // имя списка -> Set доменов, хранится в storage.local["domains_" + имя]
let allowedSites = [];
let stopPorts = false;
let cleanLinks = false;
let warnShorts = false;
let stopLoggers = false;
let pixels = new Set();
let anyway = null; // { tabId, host, until }: ссылку решили открыть как есть

let rulesLoaded = false;
const rulesReady = chrome.storage.local.get(["blocker", "guard", "pixels", ...Object.keys(LISTS).map((name) => "domains_" + name)]).then((saved) => {
  allowedSites = saved.blocker?.allowed ?? [];
  stopPorts = !!saved.guard?.ports;
  cleanLinks = !!saved.guard?.links;
  warnShorts = !!saved.guard?.shorts;
  stopLoggers = !!saved.guard?.loggers;
  pixels = new Set(saved.pixels);
  for (const name of Object.keys(LISTS)) lists[name] ??= new Set(saved["domains_" + name]?.split("\n"));
}).finally(() => { rulesLoaded = true; });

const hostOf = (url) => { try { return new URL(url).hostname; } catch { return ""; } };

function listed(domains, host) {
  for (let name = host; name; name = name.includes(".") ? name.slice(name.indexOf(".") + 1) : "") if (domains.has(name)) return true;
  return false;
}

// Тот же сайт: общий основной домен, а для адресов из цифр и имён без точки полное совпадение.
const sameSite = (a, b) => a === b || (/[a-z]\.[a-z]/.test(a) && /[a-z]\.[a-z]/.test(b) && mainDomain(a) === mainDomain(b));

function judge(request) {
  const { url, type, tabId } = request;
  const from = request.documentUrl ?? request.originUrl ?? "";
  if (from.startsWith(location.origin)) return {}; // запросы самого расширения
  const page = type === "main_frame" ? url : request.frameAncestors?.at(-1)?.url ?? from;
  const pageHost = hostOf(page);
  if (allowedSites.some((site) => pageHost === site || pageHost.endsWith("." + site))) return {};

  const host = hostOf(url);
  const own = !!from && sameSite(hostOf(from), host);
  if (type === "main_frame") {
    const agreed = anyway?.tabId === tabId && anyway.host === host && Date.now() < anyway.until;
    if (!agreed && !own && new URL(url).pathname.length > 1 && (stopLoggers && isLogger(url) || warnShorts && isShort(url))) {
      return { redirectUrl: chrome.runtime.getURL("away.html") + "#" + encodeURIComponent(url) };
    }
  } else if (stopLoggers) {
    const name = isLogger(url) || !own && isShort(url) && ["image", "imageset", "media", "object", "sub_frame", "ping", "beacon", "stylesheet", "font", "script"].includes(type) ? "loggers"
      : !own && ["image", "imageset"].includes(type) && (pixels.has(url.split(/[?#]/)[0]) || PIXEL_URLS.some((pattern) => new RegExp(pattern, "i").test(url))) ? "pixels" : "";
    if (name) {
      countOnce(name, url, tabId);
      return { cancel: true };
    }
  }
  for (const [name, { pages }] of Object.entries(LISTS)) {
    if ((type !== "main_frame" || pages) && listed(lists[name], host)) {
      countOnce(name, url, tabId);
      return type === "main_frame" ? { redirectUrl: chrome.runtime.getURL("blocked.html") + "#" + encodeURIComponent(url) } : { cancel: true };
    }
  }
  const source = hostOf(from);
  if (stopPorts && type !== "main_frame" && source && !["localhost", "127.0.0.1"].includes(source) && !source.endsWith(".localhost")
    && !sameSite(source, host) && LOCAL_URLS.some((pattern) => new RegExp(pattern).test(url))) {
    countOnce("ports", url, tabId);
    return { cancel: true };
  }
  if (stopLoggers && !own && tabId >= 0 && ["image", "imageset", "object"].includes(type)) return holdPixel(request);
  if (cleanLinks && request.method === "GET" && (type === "main_frame" || type === "sub_frame")) return withoutMarks(url);
  return {};
}

// Картинка с чужого сайта ждёт, пока страница ответит, не точка ли это: до сервера запрос ещё не дошёл.
// Не ответила за секунду или картинки там нет: загружаем как обычно.
const HOLD = 1000;
async function holdPixel({ url, tabId, frameId }) {
  const late = new Promise((done) => setTimeout(done, HOLD, false));
  const ask = () => chrome.tabs.sendMessage(tabId, { cmd: "isPixel", url }, { frameId });
  const again = () => new Promise((done) => setTimeout(done, 50)).then(ask); // страница только открывается
  const pixel = await Promise.race([late, ask().catch(again).catch(() => false)]);
  return pixel === true ? { cancel: true } : {};
}

// Картинки и скрипты Firefox запрашивает дважды: заранее и при показе. В статистике это одна блокировка.
let lastCaught = new Map(); // адрес и вкладка -> время
function countOnce(name, url, tabId) {
  const now = Date.now(), key = tabId + " " + url;
  const again = now - (lastCaught.get(key) ?? 0) < 1000;
  if (lastCaught.size > 500) lastCaught = new Map();
  lastCaught.set(key, now);
  if (!again) onCaught(name, url, tabId);
}

function withoutMarks(url) {
  const [, before, query, hash] = url.match(/^(https?:[^?#]*)\?([^#]*)(.*)$/) ?? [];
  if (!query) return {};
  const parts = query.split("&");
  const left = parts.filter((part) => !TRACKING.includes(part.split("=")[0]));
  return left.length === parts.length ? {} : { redirectUrl: before + (left.length ? "?" + left.join("&") : "") + hash };
}

// Пока списки читаются с диска, запросы ждут: иначе первые страницы открылись бы без защиты.
chrome.webRequest.onBeforeRequest.addListener((request) => (rulesLoaded ? judge(request) : rulesReady.then(() => judge(request))),
  { urls: ["<all_urls>"] }, ["blocking"]);

/* --- Подмена отпечатков в фоновых потоках из файлов сайта --- */

// Страница добавляет подмену только в потоки из blob: и data:. Файл потока дописываем по дороге:
// его адрес и правила сайта остаются прежними. В Chrome менять ответ сервера нельзя.
const WORKER_GUARDS = /^guards\/(seed|canvas|gpu|zones|bits\/\d|timezone|workers)\.js$/;
const covers = (pattern, host) => {
  const name = pattern.slice(4, -2); // «*://*.site.ru/*»
  return pattern === "<all_urls>" || (name.startsWith("*.") ? host === name.slice(2) || host.endsWith(name.slice(1)) : host === name);
};
async function workerCode(url) {
  await guardQueue;
  const host = hostOf(url); // файл потока всегда с того же сайта, что и страница
  const active = guardScripts.filter(({ matches, excludeMatches = [] }) =>
    matches.some((pattern) => covers(pattern, host)) && !excludeMatches.some((pattern) => covers(pattern, host)));
  const files = active.flatMap(({ js }) => js).filter((file) => WORKER_GUARDS.test(file));
  return (await Promise.all(files.map((file) => fetch(chrome.runtime.getURL(file)).then((r) => r.text())))).join("\n");
}

chrome.webRequest.onBeforeSendHeaders.addListener(({ requestId, url, requestHeaders }) => {
  // worker, sharedworker, serviceworker. На сайтах без https этого заголовка нет.
  if (!requestHeaders.some(({ name, value }) => name.toLowerCase() === "sec-fetch-dest" && value.endsWith("worker"))) return {};
  return workerCode(url).then((code) => {
    if (!code) return {};
    const filter = chrome.webRequest.filterResponseData(requestId);
    filter.onstart = () => filter.write(new TextEncoder().encode(code));
    filter.ondata = ({ data }) => filter.write(data);
    filter.onstop = () => filter.close();
    return {};
  });
}, { urls: ["<all_urls>"], types: ["script"] }, ["blocking", "requestHeaders"]);

async function setRules(name, domains) {
  if (domains.length) await chrome.storage.local.set({ ["domains_" + name]: domains.join("\n") });
  else await chrome.storage.local.remove("domains_" + name);
  lists[name] = new Set(domains);
}

async function applyAllowed(allowed) { allowedSites = allowed; }
async function applyPorts(on) { stopPorts = !!on; }
async function applyLinks(on) { cleanLinks = !!on; }
async function applyShorts(on) { warnShorts = on; }
async function applyLoggers(on) { stopLoggers = on; }
async function applyPixels(urls) { pixels = new Set(urls); }
async function isDanger(url) { return listed(lists.danger, hostOf(url)); }
async function openAnyway(url, tabId) {
  anyway = { tabId, host: hostOf(url), until: Date.now() + 5000 };
  await chrome.tabs.update(tabId, { url });
}

// Сторонние cookie. Исключений для отдельных сайтов у этой настройки Firefox нет.
async function applyCookies(wanted) {
  const { guard = {} } = await chrome.storage.local.get("guard");
  const setting = chrome.privacy.websites.cookieConfig;
  if (!(wanted ?? guard.cookies)) return setting.clear({});
  await setting.set({ value: { behavior: "reject_third_party" } });
  const { value, levelOfControl } = await setting.get({});
  if (value.behavior !== "reject_third_party" && levelOfControl !== "controlled_by_this_extension") throw fail("privacy_taken");
}
