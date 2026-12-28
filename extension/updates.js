// Новые версии: раз в день смотрим последний выпуск на GitHub. Скачивает его и сверяет сумму приложение,
// а ставит, когда пользователь нажмёт «Обновить» или, если он так выбрал, само при выключенном VPN.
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
  if (await installSelf()) return null;
  if (before?.version !== version) notify("update", { key: "say_update", args: { version } });
  return release;
}

async function applyUpdate() {
  const { release } = await chrome.storage.local.get("release");
  const reply = await ask({ cmd: "apply", version: release?.version ?? "" });
  if (reply.type !== "applied") throw fail(reply.code ?? "update_failed", { detail: reply.detail ?? "" });
  await chrome.storage.local.remove("release");
  await closeHostIfIdle();
  // Приложение заменило файлы в своей папке, и расширение из неё достаточно перезагрузить.
  // Подписанное лежит в самом Firefox, для него открываем страницу загрузки.
  if (await canInstallSelf()) return true;
  await chrome.tabs.create({ url: RELEASES_PAGE });
  return false;
}

// Подписанное расширение для Firefox приложение заменить не может.
const canInstallSelf = async () => !FIREFOX || (await chrome.management.getSelf()).installType === "development";

// Ставит скачанную версию без нажатия. При включённом VPN нельзя: пока расширение перезапускается,
// браузер на мгновение остаётся без прокси. Открытое окно тоже не закрываем.
let installing = null;
const installSelf = () => (installing ??= tryInstall().finally(() => { installing = null; }));

async function tryInstall() {
  const { autoInstall, release, enabled, installed } = await chrome.storage.local.get(["autoInstall", "release", "enabled", "installed"]);
  // Одну версию ставим сами один раз: если она почему-то не встала, перезапускаться по кругу нельзя.
  if (!autoInstall || !release?.ready || enabled || pending || installed === release.version) return false;
  if (await popupOpen() || !await canInstallSelf()) return false;
  await chrome.storage.local.set({ installed: release.version });
  try { await applyUpdate(); } catch { return false; } // в окне останется кнопка «Обновить»
  // За это время VPN могли включить. Файлы уже новые, и окно предложит «Применить».
  if ((await chrome.storage.local.get("enabled")).enabled) return true;
  chrome.runtime.reload();
  return true;
}

async function sayInstalled() {
  const { version } = chrome.runtime.getManifest();
  const { installed } = await chrome.storage.local.get("installed");
  if (installed === version) notify("update", { key: "say_installed", args: { version } });
}
chrome.runtime.onInstalled.addListener(({ reason }) => { if (reason === "update") sayInstalled(); });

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
  if (alarm.name === "lists") return void installSelf(); // раз в час: вдруг VPN уже выключили
  if (alarm.name !== "updates") return;
  const { autoUpdate = true } = await chrome.storage.local.get("autoUpdate");
  if (autoUpdate) checkUpdates().catch(() => {}); // нет связи: попробуем в следующий раз
});
chrome.runtime.onStartup.addListener(() => { installSelf(); });
chrome.alarms.get("updates").then((alarm) => {
  if (!alarm) chrome.alarms.create("updates", { delayInMinutes: 2, periodInMinutes: 1440 });
});
