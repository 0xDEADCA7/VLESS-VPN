// Часовой пояс страны сервера вместо настоящего. Номер страны в списке zones.js
// приходит в двоичном виде, файлами bits/*.js: иначе передать данные до скриптов страницы нельзя.
(globalThis.vlessGuards ??= []).push([(zone) => {
  if (!zone) return;

  const { apply, construct } = Reflect;
  const NativeDate = Date, NativeFormat = Intl.DateTimeFormat;
  const proto = NativeDate.prototype;
  const nativeParse = NativeDate.parse; // ниже он подменяется
  const native = Object.fromEntries(Object.getOwnPropertyNames(proto).map((name) => [name, proto[name]]));
  const time = (date) => apply(native.getTime, date, []);
  const DAY = 864e5;

  const replace = (object, name, handler) => {
    const property = Object.getOwnPropertyDescriptor(object, name);
    const key = property?.value ? "value" : "get";
    if (property?.[key]) Object.defineProperty(object, name, { ...property, [key]: new Proxy(property[key], { apply: handler }) });
  };

  /* --- Смещение пояса, в миллисекундах --- */

  const offsets = new NativeFormat("en-US", { timeZone: zone, timeZoneName: "longOffset" });
  const longName = new NativeFormat(undefined, { timeZone: zone, timeZoneName: "long" });
  const part = (format, ms) => format.formatToParts(ms).find((p) => p.type === "timeZoneName").value;
  // Для старых дат названия пояса нет, браузер берёт нынешнее с тем же смещением.
  const zoneName = (ms) => {
    const name = part(longName, ms);
    if (!/^GMT[+-]/.test(name)) return name;
    return part(longName, [1704067200000, 1719792000000].find((now) => offset(now) === offset(ms)) ?? 1704067200000);
  };
  const cache = new Map();

  function offset(ms) {
    const key = Math.floor(ms / 9e5); // пояса меняются только на границе четверти часа
    let value = cache.get(key);
    if (value === undefined) {
      const [, sign, h, m, s = 0] = part(offsets, Math.max(-864e13, Math.min(864e13, ms))).match(/([+-])(\d+):(\d+)(?::(\d+))?/) ?? [0, "+", 0, 0];
      value = (sign === "-" ? -1 : 1) * (h * 3600 + m * 60 + +s) * 1000;
      if (cache.size > 5000) cache.clear();
      cache.set(key, value);
    }
    return value;
  }

  // Местное время в настоящее. Пропущенный при переводе часов час считается по старому смещению, повторный берётся первый.
  function toUtc(local) {
    if (Number.isNaN(local)) return NaN;
    const before = offset(local - DAY), after = offset(local + DAY);
    if (before !== after && offset(local - before) !== before && offset(local - after) === after) return local - after;
    return local - before;
  }

  /* --- Date --- */

  const FIELDS = ["FullYear", "Month", "Date", "Day", "Hours", "Minutes", "Seconds", "Milliseconds"];
  const shifted = (ms) => new NativeDate(ms + offset(ms));
  const field = (name) => (target, self) => {
    const ms = time(self);
    return Number.isNaN(ms) ? NaN : apply(native["getUTC" + name], shifted(ms), []);
  };
  for (const name of FIELDS) {
    replace(proto, "get" + name, field(name));
    replace(proto, "set" + name, (target, self, args) => {
      let ms = time(self);
      if (Number.isNaN(ms) && name === "FullYear") ms = -offset(0);
      const local = Number.isNaN(ms) ? new NativeDate(NaN) : shifted(ms);
      return apply(native.setTime, self, [toUtc(apply(native["setUTC" + name], local, args))]);
    });
  }
  replace(proto, "getYear", (target, self) => field("FullYear")(target, self) - 1900);
  replace(proto, "setYear", (target, self, [year]) => {
    year = +year;
    return self.setFullYear(year >= 0 && year <= 99 ? 1900 + Math.trunc(year) : year);
  });
  replace(proto, "getTimezoneOffset", (target, self) => {
    const ms = time(self);
    return Number.isNaN(ms) ? NaN : -offset(ms) / 6e4 || 0;
  });

  // «Mon, 01 Jan 2024 10:00:00 GMT» → части обычной записи Date.
  const pieces = (ms) => {
    const [week, day, month, year, clock] = apply(native.toUTCString, shifted(ms), []).split(/,? /);
    const minutes = Math.trunc(Math.abs(offset(ms)) / 6e4);
    const pad = (n) => String(n).padStart(2, "0");
    return [`${week} ${month} ${day} ${year}`,
      `${clock} GMT${offset(ms) < 0 ? "-" : "+"}${pad(Math.floor(minutes / 60))}${pad(minutes % 60)} (${zoneName(ms)})`];
  };
  for (const [name, pick] of [["toString", (p) => p.join(" ")], ["toDateString", (p) => p[0]], ["toTimeString", (p) => p[1]]]) {
    replace(proto, name, (target, self) => {
      const ms = time(self);
      return Number.isNaN(ms) ? "Invalid Date" : pick(pieces(ms));
    });
  }

  // Есть ли в строке свой пояс. Дата без времени («2024-01-01») по стандарту считается в UTC.
  const hasZone = (text) => /^\s*[+-]?\d{4,6}(-\d\d){0,2}\s*$/.test(text) || /\dZ\s*$/i.test(text) ||
    /\b(UTC?|GMT|[ECMP][SD]T)\b/i.test(text) || /\d:\d\d.*[+-]\d\d(:?\d\d)?\s*(\(.*\))?\s*$/.test(text);
  function parse(text) {
    const ms = nativeParse(text);
    if (Number.isNaN(ms) || hasZone(text)) return ms;
    const real = new NativeDate(ms); // время с часов, которое прочитал браузер
    const local = new NativeDate(0);
    apply(native.setUTCFullYear, local, ["FullYear", "Month", "Date"].map((name) => apply(native["get" + name], real, [])));
    apply(native.setUTCHours, local, ["Hours", "Minutes", "Seconds", "Milliseconds"].map((name) => apply(native["get" + name], real, [])));
    return toUtc(time(local));
  }

  replace(NativeDate, "parse", (target, self, [text]) => parse(String(text)));
  const PageDate = new Proxy(NativeDate, {
    apply: () => new NativeDate().toString(),
    construct: (target, args, newTarget) => {
      if (args.length > 1) args = [toUtc(NativeDate.UTC(...args))];
      else if (typeof args[0] === "string") args = [parse(args[0])];
      return construct(target, args, newTarget);
    },
  });
  proto.constructor = PageDate;
  globalThis.Date = PageDate;

  /* --- Intl, Temporal и остальное --- */

  // Пояс подставляется, только если страница не выбрала свой.
  const withZone = (options) => (options === null || options?.timeZone !== undefined ? options
    : Object.assign(Object.create(Object(options)), { timeZone: zone }));
  const PageFormat = new Proxy(NativeFormat, {
    apply: (target, self, [locales, options]) => apply(target, self, [locales, withZone(options)]),
    construct: (target, [locales, options], newTarget) => construct(target, [locales, withZone(options)], newTarget),
  });
  NativeFormat.prototype.constructor = PageFormat;
  Intl.DateTimeFormat = PageFormat;
  for (const name of ["toLocaleString", "toLocaleDateString", "toLocaleTimeString"]) {
    replace(proto, name, (target, self, [locales, options]) => apply(target, self, [locales, withZone(options)]));
  }

  const { Temporal } = globalThis;
  if (Temporal) {
    const { timeZone } = new NativeFormat("en", { timeZone: zone }).resolvedOptions(); // имя, каким его пишет браузер
    replace(Temporal.Now, "timeZoneId", () => timeZone);
    for (const name of ["zonedDateTimeISO", "plainDateTimeISO", "plainDateISO", "plainTimeISO"]) {
      replace(Temporal.Now, name, (target, self, [own = timeZone]) => apply(target, self, [own]));
    }
    replace(Temporal.Instant.prototype, "toLocaleString", (target, self, [locales, options]) => apply(target, self, [locales, withZone(options)]));
  }

  // Дата изменения страницы браузер пишет по местному времени.
  if (globalThis.Document) replace(Document.prototype, "lastModified", (target, self) => {
    const local = shifted(nativeParse(apply(target, self, [])));
    const [date, clock] = local.toISOString().split(/[T.]/);
    const [year, month, day] = date.split("-");
    return `${month}/${day}/${year} ${clock}`;
  });
}, Object.values(globalThis.vlessZones)[(globalThis.vlessBits ?? []).reduce((n, bit) => n + 2 ** bit, 0)]]);
delete globalThis.vlessZones;
delete globalThis.vlessBits;
