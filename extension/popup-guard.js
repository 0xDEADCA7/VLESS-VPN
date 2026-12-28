// Вкладка «Безопасность» и список исключений, общий с вкладкой «Блокировка».
(() => {
  const ON_PAGE = ["miner", "timezone", "canvas", "gpu", "audio"]; // действуют после обновления страницы
  const NAMES = ["ports", "webrtc", "links", "shorts", "loggers", "cookies", ...ON_PAGE];
  let allowed = [];
  let working = false;

  async function render() {
    const { guard = {}, blocker = {}, stats = {}, enabled, servers = [], selected } =
      await chrome.storage.local.get(["guard", "blocker", "stats", "enabled", "servers", "selected"]);
    const count = NAMES.filter((name) => guard[name]).length;
    document.body.classList.toggle("guarded", count > 0);
    $("guard-title").textContent = t(count ? "guard_on" : "guard_off");
    $("guard-detail").textContent = t("guard_count", { count, total: NAMES.length });
    const all = count === NAMES.length;
    $("guard-all").textContent = t(all ? "turn_all_off" : "turn_all_on");
    $("guard-all").onclick = () => change(Object.fromEntries(NAMES.map((name) => [name, !all])));
    if (!working) for (const name of NAMES) $("guard-" + name).checked = !!guard[name];
    const stopped = weekTotal(stats, "ports");
    $("ports-info").textContent = stopped ? t("ports_stopped", { n: number(stopped) }) : t("ports_hint");

    const mined = weekTotal(stats, "miner");
    $("miner-info").textContent = mined ? t("miner_stopped", { n: number(mined) }) : t("miner_hint");

    const loggers = weekTotal(stats, "loggers");
    $("loggers-info").textContent = loggers ? t("loggers_stopped", { n: number(loggers) }) : t("loggers_hint");

    const zone = vlessZones[servers.find((s) => s.id === selected)?.country];
    $("timezone-info").textContent = !enabled ? t("timezone_hint") : zone ? t("timezone_now", { zone }) : t("timezone_unknown");

    allowed = blocker.allowed ?? [];
    for (const el of document.querySelectorAll(".allowed-count")) {
      el.textContent = allowed.length ? t("sites_count", { n: allowed.length }) : t("none");
    }
    renderAllowed();
  }

  async function change(values) {
    working = true;
    const controls = [...NAMES.map((name) => $("guard-" + name)), $("guard-all")];
    for (const el of controls) el.disabled = true;
    const done = await run({ cmd: "setGuard", values });
    for (const el of controls) el.disabled = false;
    working = false;
    await render();
    if (done && ON_PAGE.some((name) => name in values)) toast(t("guard_reload"));
  }

  for (const name of NAMES) {
    $("guard-" + name).addEventListener("change", (e) => change({ [name]: e.target.checked }));
  }

  // «Что это?» видна при наведении на строку и раскрывает под ней подробное описание. Открыто одно за раз.
  for (const name of NAMES) {
    const input = $("guard-" + name), row = input.closest(".switch");
    const title = row.querySelector("b"), hint = row.querySelector("small");
    title.id = name + "-title";
    hint.id ||= name + "-hint";
    row.htmlFor = input.id; // иначе подпись относилась бы к кнопке и не включала защиту
    input.setAttribute("aria-labelledby", title.id); // иначе в название попал бы текст кнопки
    input.setAttribute("aria-describedby", hint.id);
    const about = element("p", { className: "about", id: name + "-about", hidden: true });
    about.dataset.t = name + "_about";
    const what = element("button", { type: "button", className: "what" });
    what.dataset.t = "what";
    what.setAttribute("aria-controls", about.id);
    what.setAttribute("aria-expanded", "false");
    what.addEventListener("click", (e) => {
      e.preventDefault(); // кнопка внутри подписи не должна переключать защиту
      const open = about.hidden;
      for (const el of document.querySelectorAll(".about")) el.hidden = true;
      for (const el of document.querySelectorAll(".what")) el.setAttribute("aria-expanded", "false");
      about.hidden = !open;
      what.setAttribute("aria-expanded", String(open));
      if (open) for (const el of [about, row]) el.scrollIntoView({ block: "nearest" });
    });
    langReady.then(() => { for (const el of [what, about]) el.textContent = t(el.dataset.t); });
    title.after(what);
    row.after(about);
  }

  /* --- Исключения --- */

  async function renderAllowed() {
    const { site } = await siteReady;
    $("allowed-empty").hidden = allowed.length > 0;
    $("allow-current").hidden = !site || !!coveringSite(site, allowed);
    $("allow-current").textContent = t("allow_current", { site });
    $("allow-current").onclick = () => add(site);
    $("allowed-list").replaceChildren(...[...allowed].sort().map((name) => {
      const remove = element("button", { className: "quiet icon remove" }, icon(TRASH));
      remove.setAttribute("aria-label", t("remove", { name }));
      remove.addEventListener("click", async () => {
        if (await save(name, false)) toast(t("removed", { name }), { undo: () => { $("toast").hidden = true; save(name, true); } });
      });
      return element("li", {}, element("span", { textContent: name, title: name }), remove);
    }));
  }

  async function save(site, allow) {
    if (!await run({ cmd: "allowSite", site, allow })) return false;
    const open = await siteReady;
    if (open.site && coveringSite(open.site, [site])) chrome.tabs.reload(open.tabId);
    return true;
  }

  const showError = (text) => showField($("allowed-input"), $("allowed-error"), text);

  async function add(text) {
    let site = "";
    try {
      const url = new URL(text.includes("://") ? text : "http://" + text.replace(/^\*\./, ""));
      if (/^https?:$/.test(url.protocol)) site = url.hostname.replace(/^www\./, "").replace(/\.$/, "");
    } catch { /* ниже покажем ошибку */ }
    if (!/\.|^localhost$|^\[/.test(site)) return showError(t("not_a_site"));
    if (coveringSite(site, allowed)) return showError(t("already_allowed", { site }));
    if (await save(site, true)) $("allowed-input").value = ""; // при ошибке адрес остаётся в поле
  }

  // Без этого разрешения настройки прокси на окна инкогнито не действуют вовсе.
  chrome.extension.isAllowedIncognitoAccess().then((can) => { $("incognito").hidden = can; });
  // Свою страницу дополнений Firefox открывать расширениям не даёт, остаётся подсказка.
  if (!FIREFOX) $("incognito").addEventListener("click", () => chrome.tabs.create({ url: `chrome://extensions/?id=${chrome.runtime.id}` }));

  $("allowed-form").addEventListener("submit", (e) => {
    e.preventDefault();
    add($("allowed-input").value.trim().toLowerCase());
  });
  $("allowed-input").addEventListener("input", () => showError(""));
  for (const button of document.querySelectorAll(".open-allowed")) button.addEventListener("click", () => {
    showError("");
    openView("allowed");
  });

  chrome.storage.onChanged.addListener((changes) => {
    if (["guard", "blocker", "stats", "enabled", "servers", "selected"].some((key) => changes[key])) render();
  });
  document.addEventListener("langchange", render);
  langReady.then(render);
})();
