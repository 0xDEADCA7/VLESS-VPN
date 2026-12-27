// Вкладка «VPN», добавление серверов и выбор сайтов.
// $ и openView объявлены в popup-tabs.js.
const modes = [...document.querySelectorAll("input[name=mode]")];
let enabled = false;
let editing = false;
let servers = [];

// Команда фоновому процессу. Возвращает текст ошибки или пустую строку.
async function send(message) {
  try {
    const result = await chrome.runtime.sendMessage(message);
    if (result?.ok) return "";
    return t(result?.error ?? "no_worker"); // на незнакомую команду ответа нет
  } catch {
    return t("no_worker");
  }
}

let toastTimer;
function toast(text, { error = false, undo = null } = {}) {
  clearTimeout(toastTimer);
  $("toast-text").textContent = text;
  $("toast").className = error ? "error" : "";
  $("toast").hidden = !text;
  $("undo").hidden = !undo;
  $("undo").onclick = undo;
  toastTimer = setTimeout(() => { $("toast").hidden = true; }, 7000);
}

async function run(message) {
  const error = await send(message);
  if (error) toast(error, { error: true });
  return !error;
}

function showField(field, box, text) {
  box.textContent = text;
  box.hidden = !text;
  field.classList.toggle("wrong", !!text);
}

// Полоса внизу окна: вышла новая версия или её файлы уже на месте.
async function checkUpdate() {
  // Окно браузер читает с диска сразу, а фоновый процесс остаётся прежним, пока расширение не перезагрузят.
  const own = chrome.runtime.getManifest().version;
  const replaced = (await (await fetch("manifest.json", { cache: "no-store" })).json()).version !== own;
  const { release } = await chrome.storage.local.get("release");
  const newer = isNewer(release?.version, own);
  $("update").hidden = !replaced && !newer;
  const [text, button, action] = replaced ? ["update", "apply", () => chrome.runtime.reload()]
    : release?.ready ? ["update_ready", "do_update", async () => {
      $("apply-update").disabled = true;
      if (!await run({ cmd: "applyUpdate" })) $("apply-update").disabled = false;
    }]
    : ["update_out", "get_update", () => chrome.tabs.create({ url: "https://github.com/0xDEADCA7/VLESS-VPN/releases/latest" })];
  $("update-text").textContent = t(text, { version: release?.version ?? "" });
  $("apply-update").textContent = t(button);
  $("apply-update").onclick = action;
}

function element(tag, props, ...children) {
  const el = Object.assign(document.createElement(tag), props);
  el.append(...children);
  return el;
}

function icon(path) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const line = document.createElementNS(svg.namespaceURI, "path");
  line.setAttribute("d", path);
  svg.append(line);
  return svg;
}
const TRASH = "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5";
const TICK = "M4 12.5l5.5 5.5L20 7";

function countryName(code) {
  if (!code) return "—";
  try { return new Intl.DisplayNames(lang, { type: "region" }).of(code); } catch { return code; }
}

function serverInfo({ link }) {
  if (link === BYPASS_LINK) return { name: t("bypass_name"), address: t("bypass_text"), type: t("bypass_type") };
  return parseLink(link) ?? { name: "?", address: "", type: "" };
}

/* --- Серверы --- */

async function removeServer(server) {
  const { selected } = await chrome.storage.local.get("selected");
  const index = servers.findIndex((s) => s.id === server.id);
  if (!await run({ cmd: "removeServer", id: server.id })) return;
  toast(t("removed", { name: serverInfo(server).name }), {
    undo: async () => {
      $("toast").hidden = true;
      await run({ cmd: "restoreServer", server, index, selected });
    },
  });
}

function serverRow(server, { selected, checking, live }) {
  const info = serverInfo(server);
  const current = server.id === selected;
  const country = countryName(server.country);
  const testing = checking.includes(server.id);
  const locked = current && live; // работающий сервер не удаляем
  const failed = server.error && !testing && !editing;
  const last = editing ? (locked ? t("in_use") : "")
    : testing ? "…" : server.error ? t("no_reply") : server.ms != null ? t("ms", { ms: server.ms }) : "—";

  const radio = element("input", { type: "radio", name: "server", value: server.id, checked: current });
  radio.addEventListener("change", () => run({ cmd: "selectServer", id: server.id }));
  const row = element("label", { className: "cells" }, radio,
    element("span", { textContent: info.name, title: `${info.name}\n${info.address}` }),
    element("span", { textContent: country, title: country, className: "country" }),
    element("span", { textContent: info.type, title: info.type, className: "type" }),
    element("span", { textContent: last, title: failed ? t(server.error) : "", className: failed ? "ping bad" : "ping" }));
  const item = element("li", {}, row);
  if (editing && !locked) {
    const remove = element("button", { className: "quiet icon remove" }, icon(TRASH));
    remove.dataset.id = server.id;
    remove.setAttribute("aria-label", t("remove", { name: info.name }));
    remove.addEventListener("click", () => removeServer(server));
    item.append(remove);
  }
  return item;
}

function renderServers(context) {
  // Список строится заново, поэтому возвращаем фокус на то же место.
  const focused = document.activeElement;
  const id = $("servers").contains(focused) ? focused.value || focused.dataset.id : null;
  const kind = focused?.tagName;
  $("servers").replaceChildren(...servers.map((s) => serverRow(s, context)));
  if (id) [...$("servers").querySelectorAll(kind)].find((el) => (el.value || el.dataset.id) === id)?.focus();

  $("empty").hidden = servers.length > 0;
  $("list").hidden = !servers.length;
  $("check").hidden = $("add").hidden = editing;
  $("check").disabled = context.checking.length > 0;
  $("edit").textContent = t(editing ? "done" : "edit");
  $("col-last").textContent = t(editing ? "col_remove" : "col_ping");
}

function detailText(state, message, current) {
  const name = current && serverInfo(current).name;
  if (state === "busy") return t("tap_to_cancel");
  if (state === "error") return enabled ? t("blocked_while_on", { reason: message }) : t(message);
  if (state === "on") {
    const text = { answered_insecure: "on_insecure", answered_bypass: "on_bypass" }[message?.key] ?? "on_detail";
    return t(text, { name, ms: message?.args?.ms });
  }
  return current?.error ? t("server_error", { name, error: current.error }) : t("off_detail");
}

async function render() {
  const local = await chrome.storage.local.get(["enabled", "servers", "selected", "mode", "sites", "direct"]);
  const { status = { state: "off" }, checking = [] } = await chrome.storage.session.get(["status", "checking"]);
  const { state, message } = status;
  enabled = !!local.enabled;
  servers = local.servers ?? [];
  if (!servers.length) editing = false;
  const current = servers.find((s) => s.id === local.selected);

  for (const name of ["off", "busy", "on", "error"]) document.body.classList.toggle(name, name === state);
  $("title").textContent = t(state === "error" && enabled ? "state_lost" : "state_" + state);
  $("detail").textContent = detailText(state, message, current);
  $("toggle").setAttribute("aria-checked", enabled);
  $("off").hidden = !enabled;

  renderServers({ selected: local.selected, checking, live: enabled || state === "busy" });
  const count = { list: "sites_count", except: "except_count" }[local.mode];
  $("mode-label").textContent = count ? t(count, { n: siteLines(siteText(local)).length }) : t("mode_all");
}

async function connect() {
  const saved = await chrome.storage.local.get(["mode", "sites", "direct"]);
  if (!servers.length) return openAdd();
  if (saved.mode in drafts && !siteLines(siteText(saved)).length) {
    await openSites();
    return showField($("sites"), $("sites-error"), t("no_sites"));
  }
  await run({ cmd: "on" });
}

/* --- Новый сервер --- */

function openAdd() {
  openView("add");
  previewLinks();
  $("link").focus();
}

// Показывает, что распознано, ещё до добавления.
function previewLinks() {
  const known = new Set(servers.map((s) => s.link));
  const links = [...new Set(splitLinks($("link").value))];
  const parsed = links.map(parseLink);
  const wrong = links.find((link, i) => !parsed[i]);
  const fresh = links.filter((link, i) => parsed[i] && !known.has(link));
  showField($("link"), $("link-error"), wrong ? t(isWebLink(wrong) ? "link_page" : "not_a_link") : "");
  $("found").replaceChildren(...parsed.flatMap((info, i) => info ? element("li", { className: known.has(links[i]) ? "known" : "" }, icon(TICK),
    element("div", {}, element("b", { textContent: info.name }), element("small", { textContent: info.address })),
    element("span", { className: "muted", textContent: known.has(links[i]) ? t("already") : info.type })) : []));
  $("bypass-box").hidden = links.length > 0 || known.has(BYPASS_LINK);
  $("found-title").hidden = !fresh.length;
  $("save-link").disabled = !!wrong || !fresh.length;
  $("save-link").textContent = fresh.length > 1 ? t("add_servers", { n: fresh.length }) : t("add_server");
  return fresh;
}

async function addLinks() {
  const links = previewLinks();
  $("save-link").disabled = true;
  const error = await send({ cmd: "addServers", links });
  $("save-link").disabled = false;
  if (error) return showField($("link"), $("link-error"), error); // ссылка остаётся в поле
  $("link").value = "";
  openView("vpn");
  await render();
  $("servers").lastElementChild?.scrollIntoView({ block: "nearest" });
  toast(links.length > 1 ? t("added_many", { n: links.length }) : t("added", { name: parseLink(links[0]).name }));
}

async function addBypass() {
  if (!await run({ cmd: "addServers", links: [BYPASS_LINK] })) return;
  openView("vpn");
  toast(t("added", { name: t("bypass_name") }));
}

/* --- Какие сайты через VPN --- */

// У режимов «Только эти» и «Все, кроме этих» свои списки, правки хранятся здесь до сохранения.
const drafts = { list: "", except: "" };
const chosenMode = () => modes.find((r) => r.checked).value;
const siteLines = (text) => text.split(/[\s,]+/).filter(Boolean);
const siteText = ({ mode, sites = "", direct = "" }) => (mode === "except" ? direct : sites);

async function showSites() {
  const mode = chosenMode();
  $("sites-box").hidden = !(mode in drafts);
  $("sites").value = drafts[mode] ?? "";
  $("sites").placeholder = t(mode + "_example");
  showField($("sites"), $("sites-error"), "");
  await showCurrentSite();
}

// Открытый сайт добавляется в список одной кнопкой.
async function showCurrentSite() {
  const { site } = await siteReady;
  const mode = chosenMode();
  $("add-current").hidden = !site || !(mode in drafts) || !!coveringSite(site, siteLines(drafts[mode]));
  $("add-current").textContent = t("allow_current", { site });
  $("add-current").onclick = () => {
    drafts[mode] = [...siteLines(drafts[mode]), site].join("\n");
    showSites();
  };
}

async function openSites() {
  const { sites = "", direct = "", mode = "all" } = await chrome.storage.local.get(["sites", "direct", "mode"]);
  Object.assign(drafts, { list: sites, except: direct });
  modes.find((r) => r.value === mode).checked = true;
  await showSites();
  openView("sites");
}

async function saveSites() {
  const mode = chosenMode();
  if (mode in drafts) drafts[mode] = $("sites").value;
  const error = await send({ cmd: "setSites", mode, sites: drafts.list, direct: drafts.except });
  showField($("sites"), $("sites-error"), error);
  if (!error) openView("vpn");
}

async function init() {
  await langReady;
  $("toggle").addEventListener("click", () => {
    const busy = document.body.classList.contains("busy");
    return enabled || busy ? run({ cmd: "off" }) : connect();
  });
  $("retry").addEventListener("click", connect);
  $("off").addEventListener("click", () => run({ cmd: "off" }));
  $("check").addEventListener("click", () => run({ cmd: "probe" }));
  $("edit").addEventListener("click", () => { editing = !editing; render(); });
  for (const id of ["add", "add-first"]) $(id).addEventListener("click", openAdd);
  for (const id of ["bypass-first", "bypass-add"]) $(id).addEventListener("click", addBypass);
  $("link").addEventListener("input", previewLinks);
  $("save-link").addEventListener("click", addLinks);
  $("open-sites").addEventListener("click", openSites);
  $("save-sites").addEventListener("click", saveSites);
  $("sites").addEventListener("input", () => {
    drafts[chosenMode()] = $("sites").value;
    showField($("sites"), $("sites-error"), "");
    showCurrentSite();
  });
  for (const r of modes) r.addEventListener("change", showSites);
  for (const back of document.querySelectorAll(".back")) back.addEventListener("click", () => openView(lastTab));
  chrome.storage.local.onChanged.addListener(({ release }) => { if (release) checkUpdate(); });
  document.addEventListener("langchange", checkUpdate);
  chrome.storage.onChanged.addListener((changes) => {
    if (["enabled", "status", "servers", "selected", "checking", "mode", "sites", "direct"].some((k) => changes[k])) render();
  });
  document.addEventListener("langchange", () => { render(); previewLinks(); });
  await Promise.all([render(), tabReady]);
  $("servers").querySelector("li:has(:checked)")?.scrollIntoView({ block: "nearest" });
  // Плавные переходы включаем после первой отрисовки, иначе цвет разливался бы при каждом открытии.
  requestAnimationFrame(() => requestAnimationFrame(() => { document.documentElement.dataset.ready = ""; }));

  await checkUpdate();
  const fresh = servers.filter((s) => !s.checked).map((s) => s.id);
  if (fresh.length) send({ cmd: "probe", ids: fresh });
}

init();
