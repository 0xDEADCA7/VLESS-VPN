// Правила сети в Chrome: их исполняет сам браузер (declarativeNetRequest).
// Для Firefox то же делает firefox/rules.js.
const ALLOW_ID = 1;
const PER_RULE = 5000; // доменов в одном правиле
const PORTS_ID = 4000;
const LINKS_ID = 5000;
const SHORTS_ID = 5001;
const OWN_ID = 5002;     // запросы самого расширения к сервисам коротких ссылок
const TRAP_ID = 5003;    // переход на IP-логгер
const LOGGERS_ID = 5010; // содержимое страниц, этот номер и следующие
const PIXELS_ID = 6000;
const ANYWAY_ID = 1;     // правила сеанса, у них свои номера
const PRIVATE_ID = 2;

function makeRules(name, domains) {
  const { firstId, pages } = LISTS[name];
  const rules = [];
  for (let i = 0; i < domains.length; i += PER_RULE) {
    const condition = { requestDomains: domains.slice(i, i + PER_RULE) };
    // Без этого браузер блокирует только содержимое страниц, но не переход на сам сайт.
    if (pages) condition.resourceTypes = Object.values(chrome.declarativeNetRequest.ResourceType);
    rules.push({ id: firstId + rules.length, priority: 1, action: { type: "block" }, condition });
  }
  return rules;
}

async function setRules(name, domains) {
  const { firstId } = LISTS[name];
  const current = await chrome.declarativeNetRequest.getDynamicRules();
  const old = current.map((r) => r.id).filter((id) => id >= firstId && id < firstId + 1000);
  await chrome.declarativeNetRequest.updateDynamicRules({ removeRuleIds: old, addRules: makeRules(name, domains) });
}

async function applyAllowed(allowed) {
  // Правило разрешает всё содержимое страницы, открытой на этом сайте.
  const rule = {
    id: ALLOW_ID, priority: 2, action: { type: "allowAllRequests" },
    condition: { requestDomains: allowed, resourceTypes: ["main_frame"] },
  };
  await chrome.declarativeNetRequest.updateDynamicRules({
    removeRuleIds: [ALLOW_ID], addRules: allowed.length ? [rule] : [],
  });
}

const isPortsRule = (id) => id >= PORTS_ID && id < PORTS_ID + LOCAL_URLS.length;

async function applyPorts(on) {
  const { ResourceType } = chrome.declarativeNetRequest;
  const rules = LOCAL_URLS.map((regexFilter, i) => ({
    id: PORTS_ID + i, priority: 1, action: { type: "block" },
    condition: {
      regexFilter,
      isUrlFilterCaseSensitive: true, // адреса браузер сам приводит к строчным буквам
      domainType: "thirdParty", // страница роутера или своего сервера работает с собой как раньше
      excludedInitiatorDomains: ["localhost", "127.0.0.1"],
      // Обычный переход по ссылке на локальный адрес остаётся: так входят в программы на компьютере.
      resourceTypes: Object.values(ResourceType).filter((type) => type !== "main_frame"),
    },
  }));
  await chrome.declarativeNetRequest.updateDynamicRules({ removeRuleIds: rules.map((r) => r.id), addRules: on ? rules : [] });
}

async function applyLinks(on) {
  const rule = {
    id: LINKS_ID, priority: 1,
    action: { type: "redirect", redirect: { transform: { queryTransform: { removeParams: TRACKING } } } },
    condition: { regexFilter: "^https?://[^?#]+\\?", resourceTypes: ["main_frame", "sub_frame"], requestMethods: ["get"] },
  };
  await chrome.declarativeNetRequest.updateDynamicRules({ removeRuleIds: [LINKS_ID], addRules: on ? [rule] : [] });
}

/* --- Короткие ссылки и IP-логгеры --- */

// Страница сервиса без пути («bit.ly/») открывается как обычно, как и переходы внутри самого сервиса.
const toAway = (id, priority, requestDomains) => ({
  id, priority, action: { type: "redirect", redirect: { regexSubstitution: chrome.runtime.getURL("away.html") + "#\\0" } },
  condition: { requestDomains, regexFilter: "^https?://[^/]+/.+", domainType: "thirdParty", resourceTypes: ["main_frame"] },
});

async function applyShorts(on) {
  // Списки блокировки не должны мешать самому расширению узнать адрес.
  const own = { id: OWN_ID, priority: 3, action: { type: "allow" },
    condition: { requestDomains: SHORTENERS, initiatorDomains: [chrome.runtime.id], resourceTypes: ["xmlhttprequest"] } };
  await chrome.declarativeNetRequest.updateDynamicRules({
    removeRuleIds: [SHORTS_ID, OWN_ID], addRules: on ? [toAway(SHORTS_ID, 1, SHORTENERS), own] : [],
  });
}

async function applyLoggers(on) {
  const content = Object.values(chrome.declarativeNetRequest.ResourceType).filter((type) => type !== "main_frame");
  const conditions = [
    { requestDomains: LOGGERS, resourceTypes: content },
    // Короткая ссылка вместо картинки, фрейма или стиля прячет настоящий адрес.
    { requestDomains: SHORTENERS, domainType: "thirdParty", resourceTypes: ["image", "media", "object", "sub_frame", "ping", "stylesheet", "font", "script"] },
    ...PIXEL_URLS.map((regexFilter) => ({ regexFilter, isUrlFilterCaseSensitive: false, domainType: "thirdParty", resourceTypes: ["image"] })),
  ];
  const rules = conditions.map((condition, i) => ({ id: LOGGERS_ID + i, priority: 1, action: { type: "block" }, condition }));
  await chrome.declarativeNetRequest.updateDynamicRules({
    removeRuleIds: [TRAP_ID, ...rules.map((r) => r.id)], addRules: on ? [toAway(TRAP_ID, 2, LOGGERS), ...rules] : [],
  });
}

async function applyPixels(urls) {
  const current = await chrome.declarativeNetRequest.getDynamicRules();
  await chrome.declarativeNetRequest.updateDynamicRules({
    removeRuleIds: current.map((r) => r.id).filter((id) => id >= PIXELS_ID && id < PIXELS_ID + MAX_PIXELS),
    addRules: urls.map((url, i) => ({ id: PIXELS_ID + i, priority: 1, action: { type: "block" },
      condition: { urlFilter: `|${url}^`, domainType: "thirdParty", resourceTypes: ["image"] } })),
  });
}

// Пользователь решил открыть ссылку как есть: один раз и только в этой вкладке.
async function openAnyway(url, tabId) {
  const rule = { id: ANYWAY_ID, priority: 4, action: { type: "allow" }, condition: { requestDomains: [new URL(url).hostname], tabIds: [tabId], resourceTypes: ["main_frame"] } };
  await chrome.declarativeNetRequest.updateSessionRules({ removeRuleIds: [ANYWAY_ID], addRules: [rule] });
  await chrome.tabs.update(tabId, { url });
  setTimeout(() => chrome.declarativeNetRequest.updateSessionRules({ removeRuleIds: [ANYWAY_ID] }), 5000);
}

// Есть ли сайт в списке опасных: спрашиваем у самого браузера.
async function isDanger(url) {
  const { matchedRules = [] } = await chrome.declarativeNetRequest.testMatchOutcome?.({ url, type: "main_frame" }) ?? {};
  return matchedRules.some(({ ruleId }) => ruleName(ruleId) === "danger");
}

// Во вкладках инкогнито Chrome не открывает страницы расширений, поэтому короткие ссылки там идут как обычно.
async function skipPrivateTabs() {
  const tabIds = (await chrome.tabs.query({})).filter((tab) => tab.incognito).map((tab) => tab.id);
  const rule = { id: PRIVATE_ID, priority: 3, action: { type: "allow" }, condition: { requestDomains: SHORTENERS, tabIds, resourceTypes: ["main_frame"] } };
  await chrome.declarativeNetRequest.updateSessionRules({ removeRuleIds: [PRIVATE_ID], addRules: tabIds.length ? [rule] : [] });
}
chrome.tabs.onCreated.addListener((tab) => { if (tab.incognito) skipPrivateTabs(); });
skipPrivateTabs();

// Сторонние cookie.
async function applyCookies(wanted) {
  const { guard = {}, blocker } = await chrome.storage.local.get(["guard", "blocker"]);
  const setting = chrome.privacy.websites.thirdPartyCookiesAllowed;
  await chrome.contentSettings.cookies.clear({});
  if (!(wanted ?? guard.cookies)) return setting.clear({});
  await setting.set({ value: false });
  const { value, levelOfControl } = await setting.get({});
  if (value && levelOfControl !== "controlled_by_this_extension") throw fail("privacy_taken");
  // На сайтах из исключений сторонние cookie разрешены.
  for (const site of blocker?.allowed ?? []) {
    await chrome.contentSettings.cookies.set({ primaryPattern: "<all_urls>", secondaryPattern: sitePattern(site), setting: "allow" });
  }
}

const ruleName = (id) => (isPortsRule(id) ? "ports"
  : id >= LOGGERS_ID && id < LOGGERS_ID + 2 ? "loggers" : id >= LOGGERS_ID && id < PIXELS_ID + MAX_PIXELS ? "pixels"
  : Object.keys(LISTS).find((n) => id >= LISTS[n].firstId && id < LISTS[n].firstId + 1000));

// Событие есть только у расширений, загруженных из папки; наше ставится именно так.
chrome.declarativeNetRequest.onRuleMatchedDebug?.addListener(({ rule: { ruleId }, request }) => {
  const name = ruleName(ruleId);
  if (name) onCaught(name, request.url, request.tabId); // иначе это исключение для сайта
});
