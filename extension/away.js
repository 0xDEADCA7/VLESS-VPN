// Страница вместо короткой ссылки: показывает, куда она ведёт. Она же предупреждает об IP-логгерах.
// Сам конечный сайт не открывается, пока пользователь не согласится.
const hash = location.hash.slice(1);
const from = /^https?:/i.test(hash) ? hash : decodeURIComponent(hash);
const $ = (id) => document.getElementById(id);
const hostOf = (url) => (URL.canParse(url) ? new URL(url).hostname.replace(/^www\./, "") : "");
const ask = (message) => chrome.runtime.sendMessage(message).catch(() => ({}));

function show(title, text, address = "") {
  $("title").textContent = t(title);
  $("text").textContent = text;
  $("address").textContent = address;
  $("address").hidden = !address;
}

function buttons(...list) {
  for (const id of ["first", "second", "trust"]) {
    const [text, action] = list.shift() ?? [];
    $(id).hidden = !text;
    $(id).textContent = text ?? "";
    $(id).onclick = action;
  }
}

const back = [() => t("blocked_back"), async () => {
  if (history.length > 1) history.back();
  else chrome.tabs.remove((await chrome.tabs.getCurrent()).id);
}];

langReady.then(async () => {
  document.documentElement.lang = lang;
  const service = hostOf(from);
  const goBack = [back[0](), back[1]];
  const asIs = [t("away_as_is"), () => ask({ cmd: "openAnyway", url: from })];
  show("away_wait", t("away_wait_text", { service }));
  buttons(goBack);

  const { url = "", danger = "", steps = [] } = service ? await ask({ cmd: "whereTo", url: from }) : {};
  const site = hostOf(url);
  // «www.bit.ly» и «http → https» у того же сервиса это один шаг.
  const path = steps.filter((name, i) => name !== steps[i - 1]);
  document.body.classList.toggle("warning", !!danger);
  if (danger === "logger" && !url) { // сама ссылка ведёт на логгер
    show("away_logger", t("away_logger_text", { site: service }), from);
    buttons(goBack, asIs);
  } else if (!url) {
    show("away_unknown", t("away_unknown_text", { service: path.at(-1) ?? service }), from);
    buttons(goBack, ...(service ? [asIs] : []));
  } else {
    const go = /^https?:/i.test(url) ? [t("away_go", { site }), () => (danger ? ask({ cmd: "openAnyway", url }) : location.replace(url))] : null;
    if (danger) {
      show(danger === "logger" ? "away_logger" : "away_danger", t(danger === "logger" ? "away_logger_text" : "say_danger", { site }), url);
      buttons(goBack, ...(go ? [go] : []));
    } else {
      show({ key: "away_title", args: { site: site || url.split(":")[0] } }, path.length > 1 ? t("away_chain", { path: path.join(" → ") }) : t("away_text", { service }), url);
      const trust = [t("away_trust", { service }), async () => {
        if (!(await ask({ cmd: "allowSite", site: service, allow: true })).error) location.replace(url);
      }];
      buttons(...(go ? [go, goBack, trust] : [goBack]));
    }
  }
  document.documentElement.dataset.ready = "";
});
