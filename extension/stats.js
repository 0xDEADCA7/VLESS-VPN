// Статистика блокировки за неделю: storage.local.stats = { "2026-12-27": { ads, danger, custom, ports, miner, loggers, hosts } }.
// Хранятся только количества и заблокированные домены, а не страницы, которые открывал пользователь.
const STATS_DAYS = 7;
const HOSTS_PER_DAY = 300;
let caught = [];         // ещё не записанные блокировки: { name, host }
let statsQueue = Promise.resolve();

const dayKey = (date) =>
  [date.getFullYear(), date.getMonth() + 1, date.getDate()].map((n) => String(n).padStart(2, "0")).join("-");

// «ads.g.doubleclick.net» → «doubleclick.net», «x.example.co.uk» → «example.co.uk».
function mainDomain(host) {
  const parts = host.split(".");
  const double = /^[a-z]{2}$/.test(parts.at(-1)) && /^(co|com|net|org|gov|edu|ac)$/.test(parts.at(-2));
  return parts.slice(double ? -3 : -2).join(".");
}

const updateStats = (change) => (statsQueue = statsQueue.then(async () => {
  const { stats = {} } = await chrome.storage.local.get("stats");
  await chrome.storage.local.set({ stats: change(stats) });
}).catch(() => {}));

function saveCaught() {
  const batch = caught;
  caught = [];
  return updateStats((stats) => {
    const day = stats[dayKey(new Date())] ??= { hosts: {} };
    for (const { name, host } of batch) {
      day[name] = (day[name] ?? 0) + 1;
      if (host) day.hosts[host] = (day.hosts[host] ?? 0) + 1;
    }
    const hosts = Object.entries(day.hosts);
    if (hosts.length > HOSTS_PER_DAY) {
      day.hosts = Object.fromEntries(hosts.sort((a, b) => b[1] - a[1]).slice(0, HOSTS_PER_DAY));
    }
    return Object.fromEntries(Object.entries(stats).sort().slice(-STATS_DAYS));
  });
}

// Правило сработало: name это список блокировки или "ports". Вызывает rules.js.
async function onCaught(name, url, tabId) {
  const tab = tabId < 0 ? null : await chrome.tabs.get(tabId).catch(() => null);
  if (tab?.incognito) return;
  const { hostname } = new URL(url);
  const site = name === "ports" || name === "loggers" ? siteOf(tab) : tab && name === "danger" ? hostname : "";
  if (site) notify(name, { key: "say_" + name, args: { site, host: hostname } }, site);
  // О каждом невидимом пикселе не сообщаем, их много. В окне они в одном числе с логгерами.
  if (name === "pixels" || name === "loggers") return count({ name: "loggers" });
  // Для портов хранится только количество: домен здесь это адрес в домашней сети.
  // Если вкладку определить не удалось, домен не записываем: вдруг она была инкогнито.
  count(name === "ports" ? { name } : { name, host: tab && mainDomain(hostname) });
}

function count(item) {
  if (!caught.length) setTimeout(saveCaught, 1000);
  caught.push(item);
}

chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  if (msg.cmd !== "setStats") return; // сброс статистики и его отмена
  updateStats(() => msg.stats).then(() => reply({ ok: true }));
  return true;
});
