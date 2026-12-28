// Вкладка «Безопасность». storage.local.guard = { ports, miner, webrtc, links, shorts, loggers, cookies, canvas, gpu, audio, timezone }.
// Сеть защищают правила и настройки браузера, отпечатки подменяют скрипты из папки guards.
const GUARDS = ["canvas", "gpu", "audio"];

// Адреса этого компьютера и домашней сети. Несколько простых выражений:
// одно общее браузер отвергает как слишком сложное.
const LOCAL_URLS = [
  "^[a-z]+://(127|10|0)\\.[0-9.]+[:/]",
  "^[a-z]+://(192\\.168|169\\.254)\\.[0-9.]+[:/]",
  "^[a-z]+://172\\.(1[6-9]|2[0-9]|3[01])\\.[0-9.]+[:/]",
  "^[a-z]+://\\[(::|f[cd]|fe80)",
  "^[a-z]+://[a-z0-9_-]+[:/]", // localhost, router: имена без точки
  "^[a-z]+://[a-z0-9._-]+\\.(localhost|local|lan|internal|home\\.arpa)[:/]",
];

const sitePattern = (site) => (/^[\d.]+$|^\[|^[^.]+$/.test(site) ? `*://${site}/*` : `*://*.${site}/*`);

/* --- Метки слежки в ссылках --- */

const TRACKING = ["utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "utm_id", "utm_name", "utm_referrer",
  "utm_source_platform", "utm_creative_format", "utm_marketing_tactic", "fbclid", "gclid", "gclsrc", "dclid", "wbraid", "gbraid",
  "gad_source", "gad_campaignid", "srsltid", "msclkid", "yclid", "ysclid", "ymclid", "_openstat", "igshid", "igsh", "twclid", "ttclid",
  "li_fat_id", "epik", "mc_cid", "mc_eid", "mkt_tok", "_hsenc", "_hsmi", "__hssc", "__hstc", "__hsfp", "vero_id", "vero_conv",
  "oly_anon_id", "oly_enc_id", "rb_clickid", "wickedid"];

/* --- Скрипты, которые подменяют отпечатки --- */

let guardScripts = []; // то, что сейчас действует на страницах: нужно и правилам Firefox

const bitFiles = (n) => [0, 1, 2, 3, 4, 5, 6, 7].filter((bit) => n >> bit & 1).map((bit) => `guards/bits/${bit}.js`);

async function applyGuards() {
  const { guard = {}, blocker, enabled, servers = [], selected, mode, sites, direct, notices = {} } =
    await chrome.storage.local.get(["guard", "blocker", "enabled", "servers", "selected", "mode", "sites", "direct", "notices"]);
  const common = {
    excludeMatches: (blocker?.allowed ?? []).map(sitePattern),
    allFrames: true, matchOriginAsFallback: true, runAt: "document_start", world: "MAIN",
  };
  const watch = notices.prints ?? NOTICES.prints; // сообщать о снятии отпечатков
  const reports = [...(guard.miner ? ["miner"] : []), ...(watch ? ["watch"] : [])];
  // Один набор, а не по скрипту на защиту: так сохраняется порядок, watch.js и ready.js должны быть в конце.
  const prints = GUARDS.filter((name) => guard[name]);
  const js = [...(prints.length ? ["seed"] : []), ...prints, ...(prints.length ? ["workers"] : []), ...reports, ...(reports.length ? ["ready"] : [])].map((name) => `guards/${name}.js`);
  const scripts = js.length ? [{ ...common, id: "prints", js, matches: ["<all_urls>"] }] : [];
  if (reports.length) scripts.push({ ...common, id: "relay", js: ["guards/relay.js"], matches: ["<all_urls>"], world: "ISOLATED" });
  if (guard.loggers) {
    scripts.push({ ...common, id: "pixels", js: ["guards/pixels.js"], matches: ["<all_urls>"], world: "ISOLATED" });
    scripts.push({ ...common, id: "images", js: ["guards/images.js"], matches: ["<all_urls>"] });
  }
  // Часовой пояс меняется только там, где сайт видит адрес сервера.
  const country = Object.keys(vlessZones).indexOf(servers.find((s) => s.id === selected)?.country);
  const matches = mode === "list" ? parseSites(sites).map(sitePattern) : ["<all_urls>"];
  if (guard.timezone && enabled && country >= 0 && matches.length) {
    const excludeMatches = [...common.excludeMatches, ...(mode === "except" ? parseSites(direct).map(sitePattern) : [])];
    scripts.push({ ...common, id: "timezone", matches, excludeMatches: [...new Set(excludeMatches)], js: ["guards/zones.js", ...bitFiles(country), "guards/timezone.js", "guards/workers.js"] });
  }
  guardScripts = scripts;
  // Обновление расширения стирает скрипты, поэтому сверяем их при каждом запуске, но зря не трогаем.
  const describeScript = ({ id, js, matches, excludeMatches = [] }) => [id, ...js, ...[...matches].sort(), "-", ...[...excludeMatches].sort()].join(" ");
  const current = await chrome.scripting.getRegisteredContentScripts();
  if (current.map(describeScript).sort().join() === scripts.map(describeScript).sort().join()) return;
  if (current.length) await chrome.scripting.unregisterContentScripts();
  if (scripts.length) await chrome.scripting.registerContentScripts(scripts);
}

// Отдельная очередь: загрузка списков блокировки не должна задерживать защиту.
let guardQueue = Promise.resolve();
const syncGuards = () => (guardQueue = guardQueue.then(applyGuards, applyGuards));

async function applyNetwork({ ports, links, shorts, loggers, cookies, webrtc }) {
  await applyPorts(ports);
  await applyLinks(links);
  await applyShorts(!!shorts);
  await applyLoggers(!!loggers);
  if (!loggers) { // замеченные картинки храним, только пока защита включена
    await chrome.storage.local.remove("pixels");
    await applyPixels([]);
  }
  await applyCookies(!!cookies);
  await applyWebRtc(!!webrtc);
}

chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  if (msg.cmd !== "setGuard") return;
  enqueue(async () => {
    const { guard = {} } = await chrome.storage.local.get("guard");
    const next = { ...guard, ...msg.values };
    try {
      await applyNetwork(next);
    } catch (e) {
      await applyNetwork(guard).catch(() => {}); // возвращаем, как было
      throw e;
    }
    await chrome.storage.local.set({ guard: next });
    await syncGuards();
  }).then(() => reply({ ok: true }), (e) => reply({ error: describe(e) }));
  return true;
});

// Пояс зависит от VPN, сервера и списка сайтов.
chrome.storage.onChanged.addListener((changes) => {
  if (["enabled", "servers", "selected", "mode", "sites", "direct", "notices"].some((key) => changes[key])) syncGuards();
});
syncGuards();
