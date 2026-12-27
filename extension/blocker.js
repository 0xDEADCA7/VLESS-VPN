// Блокировка рекламы и опасных сайтов по спискам доменов.
// Сами правила в rules.js (для Firefox в firefox/rules.js). Блокировка работает и при
// выключенном VPN, и переживает перезапуск.
const HAGEZI = "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/";
const LISTS = {
  ads: { url: HAGEZI + "multi-onlydomains.txt", firstId: 1000 },
  danger: { url: HAGEZI + "tif.mini-onlydomains.txt", firstId: 2000, pages: true },
  custom: { firstId: 3000, pages: true },
};
const MAX_DOMAINS = 500000;  // в одном списке
const MAX_BYTES = 30e6;
const DAY = 24 * 60 * 60 * 1000;
const DOMAIN = /^(?=.{4,253}$)([a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?\.)+[a-z][a-z0-9-]*[a-z0-9]$/;

// Понимает форматы: «домен», «0.0.0.0 домен», «*.домен» и «||домен^».
function parseList(text) {
  const domains = new Set();
  for (let line of text.split("\n")) {
    line = line.split("#")[0].trim().toLowerCase();
    if (!line || line[0] === "!") continue;
    line = line
      .replace(/^(0\.0\.0\.0|127\.0\.0\.1|::1?)\s+/, "")
      .replace(/^\*\./, "")
      .replace(/^\|\|(.*)\^$/, "$1");
    if (DOMAIN.test(line) && line !== "localhost.localdomain") domains.add(line);
  }
  return [...domains];
}

async function download(url) {
  const response = await fetch(url, { cache: "no-cache", credentials: "omit", signal: AbortSignal.timeout(60000) });
  if (!response.ok) throw fail("http_error", { status: response.status });
  const text = await response.text();
  if (text.length > MAX_BYTES) throw fail("list_big");
  const domains = parseList(text);
  if (!domains.length) throw fail("list_empty");
  if (domains.length > MAX_DOMAINS) throw fail("list_many");
  return domains;
}

const readBlocker = async () => {
  const { blocker = {} } = await chrome.storage.local.get("blocker");
  return { ads: false, danger: false, custom: "", allowed: [], info: {}, ...blocker };
};

const listUrl = (name, state) => (name === "custom" ? state.custom : state[name] && LISTS[name].url);

async function refresh(name, force) {
  const state = await readBlocker();
  const url = listUrl(name, state);
  const info = state.info[name];
  if (!url) {
    await setRules(name, []);
    delete state.info[name];
  } else {
    if (!force && info?.url === url && !info.error && Date.now() - info.updated < DAY) return;
    try {
      const domains = await download(url);
      await setRules(name, domains);
      state.info[name] = { url, count: domains.length, updated: Date.now() };
    } catch (e) {
      // Прежние правила этого же списка остаются, чужие убираем.
      if (info?.url !== url) await setRules(name, []);
      state.info[name] = { ...(info?.url === url ? info : { url }), error: describe(e) };
    }
  }
  await chrome.storage.local.set({ blocker: state });
}

// Все изменения идут по очереди, чтобы не затирать друг друга.
let queue = Promise.resolve();
const enqueue = (job) => (queue = queue.then(job, job));

const refreshAll = () => enqueue(async () => {
  for (const name of Object.keys(LISTS)) await refresh(name);
});

const blockerCommands = {
  async setList({ name, value }) {
    const state = await readBlocker();
    state[name] = value;
    await chrome.storage.local.set({ blocker: state });
    await refresh(name, true);
  },
  async allowSite({ site, allow }) {
    const state = await readBlocker();
    state.allowed = state.allowed.filter((s) => s !== site);
    if (allow) state.allowed.push(site);
    await applyAllowed(state.allowed);
    await chrome.storage.local.set({ blocker: state });
    await applyCookies();
    await syncGuards(); // исключения общие с вкладкой «Безопасность»
  },
};

chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  const command = blockerCommands[msg.cmd];
  if (!command) return;
  enqueue(() => command(msg)).then(() => reply({ ok: true }), (e) => reply({ error: describe(e) }));
  return true;
});

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === "lists") refreshAll();
});
chrome.alarms.get("lists").then((alarm) => {
  // Раз в час проверяем, не старше ли списки суток: компьютер мог быть выключен.
  if (!alarm) chrome.alarms.create("lists", { delayInMinutes: 1, periodInMinutes: 60 });
});
