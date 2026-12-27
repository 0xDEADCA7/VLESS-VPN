// Раз в минуту проверяем, отвечает ли сервер: сам Xray о его молчании не сообщает.
async function checkHealth() {
  const { enabled } = await chrome.storage.local.get("enabled");
  if (!enabled || !session || pending || !navigator.onLine) return;
  const current = session;
  const same = () => session === current && !pending;
  let test = await ask({ cmd: "check" });
  if (!test.ok) {
    await new Promise((done) => setTimeout(done, 3000)); // один сбой ещё не поломка
    if (!same()) return;
    test = await ask({ cmd: "check" });
  }
  const { status } = await chrome.storage.session.get("status");
  if (!same()) return;
  if (!test.ok && status.state === "on") await setStatus("error", noAnswer(test).info);
  // Другие ошибки (например, прокси занял кто-то ещё) ответ сервера не исправляет.
  if (test.ok && status.state === "error" && /^no_(answer|cert)$/.test(status.message?.key)) {
    await setStatus("on", answered(session, test.ms));
  }
}

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === "health") checkHealth().catch(() => {}); // приложение пропало: об этом сообщит background.js
});
chrome.alarms.get("health").then((alarm) => {
  if (!alarm) chrome.alarms.create("health", { periodInMinutes: 1 });
});
