// Статистика блокировки за неделю: storage.local.stats = { "2026-12-27": { ads, danger, custom, ports, hosts } }.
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

// Событие есть только у расширений, загруженных из папки; наше ставится именно так.
chrome.declarativeNetRequest.onRuleMatchedDebug?.addListener(async ({ rule, request }) => {
  const name = Object.keys(LISTS).find((n) => rule.ruleId >= LISTS[n].firstId && rule.ruleId < LISTS[n].firstId + 1000);
  if (!name && !isPortsRule(rule.ruleId)) return; // исключение для сайта
  const tab = request.tabId < 0 ? null : await chrome.tabs.get(request.tabId).catch(() => null);
  if (tab?.incognito) return;
  const site = !name ? siteOf(tab) : tab && name === "danger" ? new URL(request.url).hostname : "";
  if (site) notify(name ? "danger" : "ports", { key: name ? "say_danger" : "say_ports", args: { site } }, site);
  // Если вкладку определить не удалось, домен не записываем: вдруг она была инкогнито.
  if (!caught.length) setTimeout(saveCaught, 1000);
  // Для портов хранится только количество: домен здесь это адрес в домашней сети.
  caught.push(!name ? { name: "ports" } : { name, host: tab && mainDomain(new URL(request.url).hostname) });
});

chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  if (msg.cmd !== "setStats") return; // сброс статистики и его отмена
  updateStats(() => msg.stats).then(() => reply({ ok: true }));
  return true;
});
