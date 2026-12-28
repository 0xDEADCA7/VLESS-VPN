// Вкладка «Настройки»: тема, язык и уведомления. Здесь же подставляются постоянные тексты окна.
(() => {
  const radios = [...document.querySelectorAll("input[name=lang]")];

  function apply() {
    document.documentElement.lang = lang;
    for (const el of document.querySelectorAll("[data-t]")) el.textContent = t(el.dataset.t);
    for (const el of document.querySelectorAll("[data-t-hint]")) el.placeholder = t(el.dataset.tHint);
    for (const el of document.querySelectorAll("[data-t-label]")) el.setAttribute("aria-label", t(el.dataset.tLabel));
    for (const r of radios) r.checked = r.value === lang;
    $("own-version").textContent = t("own_version", { version: chrome.runtime.getManifest().version });
  }

  for (const r of radios) r.addEventListener("change", async () => {
    lang = r.value;
    apply();
    document.dispatchEvent(new Event("langchange"));
    await chrome.storage.local.set({ lang });
  });
  langReady.then(apply);

  for (const r of document.querySelectorAll("input[name=theme]")) {
    r.checked = r.value === (localStorage.theme ?? "");
    r.addEventListener("change", () => { document.documentElement.dataset.theme = localStorage.theme = r.value; });
  }
  // Бегущие строки темы «Терминал» во время подключения.
  const byte = () => Math.floor(Math.random() * 256).toString(16).padStart(2, "0");
  $("rain").textContent = Array.from({ length: 60 }, (_, i) =>
    `${(i * 16).toString(16).padStart(4, "0")}  ${Array.from({ length: 16 }, byte).join(" ")}`).join("\n");

  for (const name of Object.keys(NOTICES)) {
    const row = document.createElement("label");
    row.className = "switch";
    row.innerHTML = `<span><b data-t="notice_${name}"></b><small data-t="hint_${name}"></small></span><input type="checkbox" role="switch" id="notice-${name}">`;
    $("notices").append(row);
    $("notice-" + name).addEventListener("change", async (e) => {
      const { notices = {} } = await chrome.storage.local.get("notices");
      await chrome.storage.local.set({ notices: { ...notices, [name]: e.target.checked } });
    });
  }
  chrome.storage.local.get("notices").then(({ notices = {} }) => {
    for (const name of Object.keys(NOTICES)) $("notice-" + name).checked = notices[name] ?? NOTICES[name];
  });
  chrome.storage.local.get("autoUpdate").then(({ autoUpdate = true }) => { $("auto-update").checked = autoUpdate; });
  $("auto-update").addEventListener("change", (e) => chrome.storage.local.set({ autoUpdate: e.target.checked }));
  chrome.storage.local.get("autoInstall").then(({ autoInstall = false }) => { $("auto-install").checked = autoInstall; });
  $("auto-install").addEventListener("change", (e) => chrome.storage.local.set({ autoInstall: e.target.checked }));
  chrome.storage.local.get("keepLog").then(({ keepLog = false }) => { $("keep-log").checked = keepLog; });
  $("keep-log").addEventListener("change", async ({ target }) => {
    target.disabled = true;
    const done = await run({ cmd: "setLog", keep: target.checked });
    target.disabled = false;
    if (done && !target.checked) toast(t("log_erased"));
  });
  $("check-updates").addEventListener("click", async () => {
    $("check-updates").disabled = true;
    toast(t("checking_updates"));
    const reply = await chrome.runtime.sendMessage({ cmd: "checkUpdates" }).catch(() => null);
    $("check-updates").disabled = false;
    if (!reply?.ok) toast(t(reply?.error ?? "no_worker"), { error: true });
    else toast(reply.release ? "" : t("no_updates")); // о новой версии скажет полоса внизу
  });
  $("test-notice").addEventListener("click", () => run({ cmd: "testNotice" })); // run объявлен в popup.js
})();
