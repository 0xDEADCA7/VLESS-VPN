// Короткие ссылки и IP-логгеры. Правила сети для них в rules.js (для Firefox в firefox/rules.js),
// страница предупреждения в away.html.
const SHORTENERS = ["bit.ly", "bitly.ws", "j.mp", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd", "v.gd", "buff.ly", "cutt.ly", "rebrand.ly",
  "clck.ru", "vk.cc", "u.to", "goo.su", "qps.ru", "inlnk.ru", "surl.li", "shorturl.at", "shorturl.asia", "rb.gy", "t.ly", "tiny.cc", "tiny.one",
  "bl.ink", "s.id", "soo.gd", "x.gd", "da.gd", "tny.im", "kutt.it", "lnkd.in", "trib.al", "dlvr.it", "hubs.ly", "qr.ae", "adf.ly", "ouo.io",
  "shorte.st", "snip.ly", "short.gy", "urlz.fr", "l.ead.me", "2u.pw", "n9.cl", "reurl.cc", "clk.sh", "linktr.im"];

// Сервисы, которые дают ссылку или картинку, чтобы узнать IP открывшего. Второй ряд: их имена для маскировки.
const LOGGERS = ["iplogger.org", "iplogger.com", "iplogger.ru", "iplogger.co", "iplogger.cn", "iplogger.info", "iplogger.us", "ipgrabber.ru", "ipgraber.ru",
  "iplis.ru", "iplo.ru", "2no.co", "yip.su", "02ip.ru", "ezstat.ru", "maper.info", "wl.gl",
  "grabify.link", "grabify.org", "grabify.icu", "blasze.com", "blasze.tk", "ps3cfw.com", "ip-trap.com", "iptrackeronline.com", "whatstheirip.com",
  "canarytokens.com", "canarytokens.org", "webresolver.nl", "skypegrab.net",
  "bmwforum.co", "leancoding.co", "spottyfly.com", "stopify.co", "freegiftcards.co", "joinmy.site", "youshouldclick.us", "crabrave.pw",
  "catsnthing.com", "catsnthings.fun", "curiouscat.club", "fortnitechat.site", "fortnight.space", "lovebird.guru", "trulove.guru", "dateing.club",
  "otherhalf.life", "shrekis.life", "headshot.monster", "gaming-at-my.best", "progaming.monster", "yourmy.monster", "gamingfun.me", "cheapcinema.club",
  "screenshare.host", "imageshare.best", "screenshot.best", "screenshare.pics", "myprivate.pics", "noodshare.pics", "photovault.pics", "imagehost.pics",
  "xn--yotu-1ra.be", "xn--discrd-zxa.com", "xn--minecrft-5za.com", "xn--disordapp-s3a.com"];

// Невидимые картинки, которые сообщают, что страницу или письмо открыли. Узнаём по адресу, ещё до загрузки.
const PIXEL_URLS = [
  "^https?://[^?#]*/(tracking[_-]?)?(pixel|1x1|1px|webbug|beacon)\\.(gif|png|jpg|php|aspx?)([?#]|$)",
  "^https?://[^?#]*/(track|tracking|trk|email|mail)/(open|o|opened|pixel)([/?.]|$)",
  "^https?://[^?#]*/(wf/open|open\\.(php|aspx|gif|png))([?]|$)",
];
const MAX_PIXELS = 300; // замеченных на страницах, см. guards/pixels.js

const inDomains = (domains, host) => domains.some((name) => host === name || host.endsWith("." + name));
const isShort = (url) => inDomains(SHORTENERS, new URL(url).hostname) && new URL(url).pathname.length > 1;
const isLogger = (url) => inDomains(LOGGERS, new URL(url).hostname);

/* --- Куда ведёт короткая ссылка --- */

// fetch не показывает расширению адрес перенаправления, а событие браузера показывает.
const redirects = new Map(); // адрес запроса -> функция, которая ждёт его перенаправления
chrome.webRequest.onHeadersReceived.addListener(({ url, statusCode, responseHeaders, tabId }) => {
  if (tabId !== -1 || statusCode < 300 || statusCode > 399) return;
  const location = responseHeaders.find((h) => h.name.toLowerCase() === "location")?.value;
  if (location) redirects.get(url)?.(location);
}, { urls: SHORTENERS.flatMap((name) => [`*://${name}/*`, `*://*.${name}/*`]) }, !chrome.webRequest.OnBeforeSendHeadersOptions?.EXTRA_HEADERS ? ["responseHeaders"] : ["responseHeaders", "extraHeaders"]);

async function nextStop(url) {
  const { href } = Object.assign(new URL(url), { hash: "" });
  const redirected = new Promise((done) => redirects.set(href, done));
  // Ошибкой заканчиваются и перенаправления в программы (tg://, intent://), но адрес из них событие покажет.
  const response = await fetch(href, { redirect: "manual", credentials: "omit", cache: "no-store", signal: AbortSignal.timeout(10000) }).catch(() => null);
  // Событие может прийти чуть позже ответа.
  let next = response?.type === "opaqueredirect" || !response ? await Promise.race([redirected, new Promise((done) => setTimeout(done, 1000))]) : "";
  redirects.delete(href);
  // t.co отвечает браузеру не перенаправлением, а страницей с адресом внутри.
  if (!next && response?.ok) next = (await response.text()).match(/<meta[^>]+http-equiv=["']?refresh["']?[^>]+url=([^"'>]+)/i)?.[1].replaceAll("&amp;", "&");
  return next ? unwrap(new URL(next.trim(), href).href) : "";
}

// Страницы-прокладки, у которых настоящий адрес лежит в параметре.
function unwrap(url) {
  const { hostname, pathname, searchParams } = new URL(url);
  const at = hostname.replace(/^www\./, "") + pathname;
  const name = /^(m\.)?(vk\.com|vk\.ru|vkontakte\.ru)\/away(\.php)?$/.test(at) ? "to" : at === "sba.yandex.ru/redirect" ? "url"
    : /^(l|lm)\.facebook\.com\/l\.php$/.test(at) ? "u" : at === "google.com/url" ? "q" : "";
  const inside = name && searchParams.get(name);
  return inside && URL.canParse(inside) ? new URL(inside).href : url;
}

// Проходит всю цепочку, если ссылку сокращали много раз. Обращается только к сервисам коротких ссылок:
// на логгере и на любом другом сайте останавливается. steps: сервисы по порядку.
async function whereTo(start) {
  if (isLogger(start)) return { danger: "logger" };
  const steps = [];
  const seen = new Set();
  let url = start;
  while (/^https?:/.test(url) && isShort(url) && !isLogger(url)) {
    steps.push(new URL(url).hostname.replace(/^www\./, ""));
    seen.add(url);
    url = await nextStop(url).catch(() => "");
    // Цепочка оборвалась, замкнулась или слишком длинная: конечного адреса нет.
    if (!url || seen.has(url) || steps.length >= 20) return { steps };
  }
  const web = /^https?:/.test(url);
  return { url, steps, danger: web && isLogger(url) ? "logger" : web && await isDanger(url) ? "list" : "" };
}

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  const job = { whereTo: () => whereTo(msg.url), openAnyway: () => openAnyway(msg.url, sender.tab.id) }[msg.cmd];
  if (!job) return;
  job().then((answer) => reply(answer ?? {}), () => reply({}));
  return true;
});

/* --- Невидимые картинки, замеченные на страницах --- */

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (msg.cmd !== "pixel" || !siteOf(sender.tab)) return;
  const { origin, pathname, hostname } = new URL(msg.url);
  if ([sender.url, sender.tab.url].some((page) => URL.canParse(page) && mainDomain(new URL(page).hostname) === mainDomain(hostname))) return;
  enqueue(async () => {
    const { guard = {}, pixels = [] } = await chrome.storage.local.get(["guard", "pixels"]);
    const known = pixels.includes(origin + pathname);
    if (!guard.loggers || known !== !!msg.wrong) return;
    const next = msg.wrong ? pixels.filter((url) => url !== origin + pathname) : [...pixels, origin + pathname].slice(-MAX_PIXELS);
    await chrome.storage.local.set({ pixels: next });
    await applyPixels(next);
  }).then(() => reply({}), () => reply({}));
  return true;
});
