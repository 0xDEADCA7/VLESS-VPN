// Уведомления системы. Что показывать, выбирают на вкладке «Настройки».
let noticeQueue = Promise.resolve();

async function showNotice(id, title, message) {
  const { lang: saved } = await chrome.storage.local.get("lang");
  if (MESSAGES[saved]) lang = saved; // язык могли сменить после запуска
  await chrome.notifications.create(id, { type: "basic", iconUrl: "icon.png", title: t(title), message: t(message) });
}

// О каждом сайте сообщаем один раз, пока браузер не перезапустят.
const notify = (name, message, site = "") => (noticeQueue = noticeQueue.then(async () => {
  const { notices = {} } = await chrome.storage.local.get("notices");
  if (!(notices[name] ?? NOTICES[name])) return;
  if (site) {
    const { noticed = [] } = await chrome.storage.session.get("noticed");
    if (noticed.includes(`${name} ${site}`)) return;
    await chrome.storage.session.set({ noticed: [...noticed, `${name} ${site}`] });
  }
  await showNotice(name + site, "notice_" + name, message);
}).catch(() => {}));

const siteOf = (tab) => (tab?.url?.startsWith("http") && !tab.incognito ? new URL(tab.url).hostname.replace(/^www\./, "") : "");

const popupOpen = async () => (FIREFOX ? chrome.extension.getViews({ type: "popup" })
  : await chrome.runtime.getContexts({ contextTypes: ["POPUP"] })).length > 0;

// VPN: сообщаем о самом сбое и о его конце, но не о каждой неудачной попытке между ними.
let statusQueue = Promise.resolve();
async function noticeStatus({ state, message }) {
  if (state !== "error" && state !== "on" && state !== "off") return;
  const { enabled } = await chrome.storage.local.get("enabled");
  const { fallen = false } = await chrome.storage.session.get("fallen");
  const failed = state === "error" && !!enabled;
  if (failed === fallen) return;
  await chrome.storage.session.set({ fallen: failed });
  // Окно открыто: пользователь и так всё видит.
  if (await popupOpen()) return;
  if (failed) {
    // Подробности Xray длинные и на английском, они есть в окне.
    const reason = { ...message, args: { ...message?.args, detail: "" } };
    notify("down", { key: "blocked_while_on", args: { reason } });
  }
  else if (state === "on") notify("up", "say_up");
}
chrome.storage.session.onChanged.addListener(({ status }) => {
  if (status?.newValue) statusQueue = statusQueue.then(() => noticeStatus(status.newValue)).catch(() => {});
});

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (msg.cmd === "print" && ["canvas", "audio"].includes(msg.kind)) { // из guards/relay.js
    const site = siteOf(sender.tab);
    if (site) chrome.storage.local.get("guard").then(({ guard = {} }) =>
      notify("prints", { key: guard[msg.kind] ? "say_print_fake" : "say_print_real", args: { site, kind: { key: "print_" + msg.kind } } }, site));
  } else if (msg.cmd === "print" && msg.kind === "miner") {
    const site = siteOf(sender.tab);
    if (!site) return;
    notify("miner", { key: "say_miner", args: { site } }, site);
    count({ name: "miner" });
  } else if (msg.cmd === "testNotice") {
    showNotice("test", "notice_test", "say_test").then(() => reply({ ok: true }), (e) => reply({ error: describe(e) }));
    return true;
  }
});

chrome.notifications.onClicked.addListener((id) => {
  chrome.notifications.clear(id);
  chrome.action.openPopup?.().catch(() => {}); // откроется, только если окно браузера активно
});
