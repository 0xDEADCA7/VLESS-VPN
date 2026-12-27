// Статистика на вкладке «Блокировка». renderStats вызывает popup-blocker.js.
const number = (n) => n.toLocaleString(lang);
const dayTotal = (day) => (day?.ads ?? 0) + (day?.danger ?? 0) + (day?.custom ?? 0);

// Последние семь дней по порядку, сегодня в конце.
function weekDays(stats) {
  return Array.from({ length: 7 }, (_, i) => {
    const date = new Date();
    date.setHours(12, 0, 0, 0);
    date.setDate(date.getDate() - 6 + i);
    const key = [date.getFullYear(), date.getMonth() + 1, date.getDate()].map((n) => String(n).padStart(2, "0")).join("-");
    return { date, today: i === 6, day: stats[key], total: dayTotal(stats[key]) };
  });
}

const weekTotal = (stats, name) => weekDays(stats).reduce((n, { day }) => n + (day?.[name] ?? 0), 0);

function renderStats(stats) {
  const week = weekDays(stats);
  const total = week.reduce((n, d) => n + d.total, 0);
  const max = Math.max(1, ...week.map((d) => d.total));

  // Большое число показывает сегодня, а при наведении на столбик — его день.
  const show = ({ today, date, total: count }) => {
    $("stat-number").textContent = number(count);
    $("stat-label").textContent = !total ? t("stats_empty") : today ? t("blocked_today")
      : t("blocked_on", { day: date.toLocaleDateString(lang, { day: "numeric", month: "long" }) });
  };
  show(week[6]);
  $("stat-week").textContent = number(total);
  $("stat-week").parentElement.hidden = !total;

  const focused = [...$("bars").children].indexOf(document.activeElement);
  $("bars").replaceChildren(...week.map((d, i) => {
    const mark = element("i");
    mark.style.height = d.total ? `max(4px, ${d.total / max * 100}%)` : "2px";
    const day = d.date.toLocaleDateString(lang, { day: "numeric", month: "long" });
    const bar = element("button", { className: d.today ? "today" : "", tabIndex: d.today ? 0 : -1 },
      element("span", {}, mark), element("small", { textContent: d.date.toLocaleDateString(lang, { weekday: "short" }) }));
    bar.setAttribute("aria-label", `${day}: ${number(d.total)}`);
    for (const event of ["mouseenter", "focus"]) bar.addEventListener(event, () => show(d));
    for (const event of ["mouseleave", "blur"]) bar.addEventListener(event, () => show(week[6]));
    bar.addEventListener("keydown", (e) => {
      const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
      if (step) $("bars").children[i + step]?.focus();
    });
    return bar;
  }));
  $("bars").children[focused]?.focus();

  const hosts = {};
  for (const { day } of week) {
    for (const [host, n] of Object.entries(day?.hosts ?? {})) hosts[host] = (hosts[host] ?? 0) + n;
  }
  const top = Object.entries(hosts).sort((a, b) => b[1] - a[1]).slice(0, 5);
  $("top").hidden = !top.length;
  $("top-list").replaceChildren(...top.map(([host, n]) => {
    const mark = element("i");
    mark.style.width = `max(4px, ${n / top[0][1] * 100}%)`;
    return element("li", {}, element("span", { textContent: host, title: host }), element("b", { textContent: number(n) }), mark);
  }));
  $("reset-stats").hidden = !total;
}

$("reset-stats").addEventListener("click", async () => {
  const { stats } = await chrome.storage.local.get("stats");
  if (await run({ cmd: "setStats", stats: {} })) {
    toast(t("stats_cleared"), { undo: () => { $("toast").hidden = true; run({ cmd: "setStats", stats }); } });
  }
});
