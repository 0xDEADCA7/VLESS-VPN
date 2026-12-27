// Новые версии: раз в день смотрим последний выпуск на GitHub. Скачивает его и сверяет сумму приложение,
// а ставит, когда пользователь нажмёт «Обновить».
const RELEASES_PAGE = "https://github.com/0xDEADCA7/VLESS-VPN/releases/latest";
const RELEASES = "https://api.github.com/repos/0xDEADCA7/VLESS-VPN/releases/latest";

let updateCheck = null; // идущая проверка: вторую одновременно не начинаем
const checkUpdates = () => (updateCheck ??= findUpdate().finally(() => { updateCheck = null; }));

async function findUpdate() {
  const response = await fetch(RELEASES, { cache: "no-store", signal: AbortSignal.timeout(20000) });
  // 404 значит, что ни одного выпуска ещё нет.
  if (!response.ok && response.status !== 404) throw fail("http_error", { status: response.status });
  const version = response.ok ? (await response.json()).tag_name?.replace(/^v/, "") ?? "" : "";
  if (!isNewer(version, chrome.runtime.getManifest().version)) {
    await chrome.storage.local.remove("release");
    return null;
  }
  const { release: before } = await chrome.storage.local.get("release");
  // Приложение старое или не установлено: в окне будет ссылка на страницу загрузки.
  const reply = await ask({ cmd: "download", version }).catch(() => null);
  await closeHostIfIdle();
  const release = { version, ready: reply?.type === "downloaded" };
  await chrome.storage.local.set({ release });
  if (before?.version !== version) notify("update", { key: "say_update", args: { version } });
  return release;
}

async function applyUpdate() {
  const { release } = await chrome.storage.local.get("release");
  const reply = await ask({ cmd: "apply", version: release?.version ?? "" });
  if (reply.type !== "applied") throw fail(reply.code ?? "update_failed", { detail: reply.detail ?? "" });
  await chrome.storage.local.remove("release");
  // Приложение заменило файлы в своей папке, и расширение из неё достаточно перезагрузить.
  // Подписанное лежит в самом Firefox, для него открываем страницу загрузки.
  if (!FIREFOX || (await chrome.management.getSelf()).installType === "development") return true;
  await chrome.tabs.create({ url: RELEASES_PAGE });
  return false;
}

chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  if (msg.cmd === "checkUpdates") {
    checkUpdates().then((release) => reply({ ok: true, release }), (e) => reply({ error: describe(e) }));
  } else if (msg.cmd === "applyUpdate") {
    // Ответ должен дойти до окна раньше, чем оно закроется вместе с расширением.
    applyUpdate().then((reload) => { reply({ ok: true }); if (reload) setTimeout(() => chrome.runtime.reload(), 300); }, (e) => reply({ error: describe(e) }));
  } else return;
  return true;
});

chrome.alarms.onAlarm.addListener(async (alarm) => {
  if (alarm.name !== "updates") return;
  const { autoUpdate = true } = await chrome.storage.local.get("autoUpdate");
  if (autoUpdate) checkUpdates().catch(() => {}); // нет связи: попробуем в следующий раз
});
chrome.alarms.get("updates").then((alarm) => {
  if (!alarm) chrome.alarms.create("updates", { delayInMinutes: 2, periodInMinutes: 1440 });
});
