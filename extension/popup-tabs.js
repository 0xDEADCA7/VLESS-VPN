// Экраны окна: вкладки и вложенные экраны. Последняя вкладка запоминается.
const $ = (id) => document.getElementById(id);
const tabs = [...document.querySelectorAll("[role=tab]")];

let lastTab = "vpn"; // сюда ведёт кнопка «Назад»

function openView(name) {
  document.body.dataset.view = name;
  for (const panel of document.querySelectorAll("main")) panel.hidden = panel.id !== "panel-" + name;
  for (const tab of tabs) {
    const current = tab.id === "tab-" + name;
    tab.setAttribute("aria-selected", current);
    tab.tabIndex = current ? 0 : -1;
    if (current) lastTab = name;
  }
}

for (const [i, tab] of tabs.entries()) {
  tab.addEventListener("click", () => {
    openView(tab.id.slice(4));
    chrome.storage.local.set({ tab: tab.id });
  });
  tab.addEventListener("keydown", (e) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!step) return;
    const next = tabs[(i + step + tabs.length) % tabs.length];
    next.focus();
    next.click();
  });
}

// Сайт, открытый во вкладке браузера.
const siteReady = chrome.tabs.query({ active: true, currentWindow: true }).then(([tab]) =>
  tab?.url?.startsWith("http") ? { site: new URL(tab.url).hostname.replace(/^www\./, ""), tabId: tab.id } : {});
// Исключение, под которое подпадает сайт: он сам или его основной домен.
const coveringSite = (site, allowed) => allowed.find((name) => site === name || site.endsWith("." + name));

openView("vpn");
const tabReady = chrome.storage.local.get("tab").then(({ tab }) => {
  if (tabs.some((t) => t.id === tab)) openView(tab.slice(4));
});
