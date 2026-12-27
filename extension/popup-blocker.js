// Вкладка «Блокировка». Функции $, send, toast объявлены в popup-tabs.js и popup.js.
(() => {
  const NAMES = ["ads", "danger", "custom"];
  const CONTROLS = ["ads", "danger", "allow", "custom", "custom-save"];
  let site = "";
  let tabId;
  let covering;        // исключение, которое действует на открытый сайт
  let saved = "";      // сохранённая ссылка на свой список
  let working = null;  // { name, text } — что сейчас загружается

  function hint(name, text, isError) {
    $(name + "-info").textContent = text;
    $(name + "-info").className = isError ? "bad" : "";
  }

  // Ссылку на страницу файла в GitHub превращаем в ссылку на сам файл.
  const rawUrl = (url) =>
    url.replace(/^https:\/\/github\.com\/([^/]+\/[^/]+)\/(?:blob|raw)\//, "https://raw.githubusercontent.com/$1/");

  function renderButton() {
    const value = rawUrl($("custom").value.trim());
    const remove = saved && value === saved;
    $("custom-save").textContent = t(remove ? "remove_list" : "load_list");
    $("custom-save").disabled = !!working || (!value && !saved);
  }

  async function render() {
    const { blocker = {}, stats = {} } = await chrome.storage.local.get(["blocker", "stats"]);
    const { info = {}, allowed = [] } = blocker;
    const about = { ads: t("ads_hint"), danger: t("danger_hint"), custom: t("custom_hint") };
    for (const name of NAMES) {
      const { count, error } = info[name] ?? {};
      if (working?.name === name) hint(name, working.text);
      else if (error) hint(name, t(count ? "list_error_kept" : "list_error", { error }), true);
      else if (!count) hint(name, about[name]);
      else {
        const week = weekTotal(stats, name);
        const domains = { key: "domains", args: { n: count } };
        hint(name, week ? t("list_stats", { week: number(week), domains }) : t(domains));
      }
    }
    if (!working) { // пока команда выполняется, переключатели стоят так, как их поставил пользователь
      $("ads").checked = !!blocker.ads;
      $("danger").checked = !!blocker.danger;
      covering = coveringSite(site, allowed);
      $("allow").checked = !covering;
    }
    if (saved !== (blocker.custom || "") || !$("custom").value) {
      saved = blocker.custom || "";
      if (document.activeElement !== $("custom")) $("custom").value = saved;
    }
    renderButton();

    const total = NAMES.reduce((n, name) => n + (info[name]?.count ?? 0), 0);
    document.body.classList.toggle("blocking", total > 0);
    renderStats(stats);
    $("block-title").textContent = t(total ? "block_on" : "block_off");
    $("block-detail").textContent = total ? "" : t("block_off_hint");
    $("allow-row").hidden = !site || !total;
    $("allow-site").textContent = site;
  }

  async function run(message, name, text) {
    working = { name, text: t(text) };
    for (const id of CONTROLS) $(id).disabled = true;
    await render();
    const error = await send(message);
    working = null;
    for (const id of CONTROLS) $(id).disabled = false;
    await render();
    if (error) toast(error, { error: true });
    return !error;
  }

  for (const name of ["ads", "danger"]) {
    $(name).addEventListener("change", (e) => {
      const value = e.target.checked;
      run({ cmd: "setList", name, value }, name, value ? "loading" : "removing");
    });
  }
  $("custom").addEventListener("input", renderButton);
  $("custom-form").addEventListener("submit", (e) => {
    e.preventDefault();
    let value = rawUrl($("custom").value.trim());
    if (value && !(URL.canParse(value) && value.startsWith("https://"))) return hint("custom", t("need_https"), true);
    if (value === saved) value = ""; // кнопка «Убрать»
    $("custom").value = value;
    $("custom").blur();
    run({ cmd: "setList", name: "custom", value }, "custom", value ? "loading" : "removing");
  });
  $("allow").addEventListener("change", async (e) => {
    const done = await run({ cmd: "allowSite", site: covering ?? site, allow: !e.target.checked });
    if (done) chrome.tabs.reload(tabId);
  });

  chrome.storage.onChanged.addListener((changes) => {
    if (changes.blocker || changes.stats) render();
  });
  document.addEventListener("langchange", render);
  siteReady.then(async (open) => {
    await langReady;
    site = open.site ?? "";
    tabId = open.tabId;
    render();
  });
})();
