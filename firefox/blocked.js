// Страница вместо опасного сайта. Chrome показывает свою, а Firefox молча остался бы на прежней странице.
const target = decodeURIComponent(location.hash.slice(1));

langReady.then(() => {
  const site = URL.canParse(target) ? new URL(target).hostname : "";
  document.documentElement.lang = lang;
  document.getElementById("title").textContent = t("blocked_title");
  document.getElementById("text").textContent = t("blocked_text", { site });
  const back = document.getElementById("back"), open = document.getElementById("open");
  back.textContent = t("blocked_back");
  open.textContent = t("blocked_open");
  open.hidden = !site;
  back.addEventListener("click", async () => {
    if (history.length > 1) history.back();
    else chrome.tabs.remove((await chrome.tabs.getCurrent()).id);
  });
  open.addEventListener("click", async () => {
    // Дальше сайт открывается как исключение, убрать его можно на вкладке «Блокировка».
    const answer = await chrome.runtime.sendMessage({ cmd: "allowSite", site, allow: true });
    if (!answer.error) location.replace(target);
  });
  document.documentElement.dataset.ready = "";
});
