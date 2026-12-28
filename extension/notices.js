// События, о которых можно сообщать, и включены ли они сразу после установки.
// Выбор пользователя: storage.local.notices = { имя: true или false }.
const NOTICES = { down: true, up: false, prints: true, ports: true, miner: true, loggers: true, danger: true, update: true };

// «0.13.10» новее, чем «0.13.9».
function isNewer(version, than) {
  if (!/^\d+\.\d+\.\d+$/.test(version ?? "")) return false;
  const [a, b] = [version, than].map((v) => v.split(".").map(Number));
  const at = a.findIndex((n, i) => n !== b[i]);
  return at >= 0 && a[at] > b[at];
}
