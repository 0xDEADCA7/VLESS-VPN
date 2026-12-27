// Правила сети в Chrome: их исполняет сам браузер (declarativeNetRequest).
// Для Firefox то же делает firefox/rules.js.
const ALLOW_ID = 1;
const PER_RULE = 5000; // доменов в одном правиле
const PORTS_ID = 4000;
const LINKS_ID = 5000;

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

// Событие есть только у расширений, загруженных из папки; наше ставится именно так.
chrome.declarativeNetRequest.onRuleMatchedDebug?.addListener(({ rule: { ruleId }, request }) => {
  const name = isPortsRule(ruleId) ? "ports" : Object.keys(LISTS).find((n) => ruleId >= LISTS[n].firstId && ruleId < LISTS[n].firstId + 1000);
  if (name) onCaught(name, request.url, request.tabId); // иначе это исключение для сайта
});
