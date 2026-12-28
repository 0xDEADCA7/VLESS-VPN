// Замена функций браузера и фонового процесса для tests/preview.py.
const countries = { nl: "Amsterdam", de: "Frankfurt", fi: "Helsinki", se: "Stockholm" };
const fakeLinks = {
  nl: "vless://11111111-2222-3333-4444-555555555555@nl.example.com:443?security=reality#Amsterdam",
  de: "trojan://p@de.example.com:443#Frankfurt",
  fi: "hy2://p@fi.example.com:443#Helsinki",
  se: "ss://YWVzLTI1Ni1nY206cA@se.example.com:8388#Stockholm",
};
const pause = (ms) => new Promise((done) => setTimeout(done, ms));
const LIST_SIZES = { ads: 195851, danger: 130602, custom: 1200 };

function firstData() {
  const stats = {};
  [640, 912, 388, 1204, 1530, 2210, 1284].forEach((n, i) => {
    const day = new Date();
    day.setDate(day.getDate() - 6 + i);
    stats[[day.getFullYear(), day.getMonth() + 1, day.getDate()].map((x) => String(x).padStart(2, "0")).join("-")] = { ads: n - 9, danger: 9, hosts: {} };
  });
  return {
    tab: "tab-security", selected: "nl", stats,
    servers: Object.keys(countries).map((id, i) => ({ id, link: fakeLinks[id], country: id.toUpperCase(), ms: [38, 44, 52, 57][i], checked: 1, error: null })),
    blocker: { ads: true, danger: true, allowed: [], info: { ads: { count: LIST_SIZES.ads }, danger: { count: LIST_SIZES.danger } } },
    guard: Object.fromEntries(["ports", "miner", "webrtc", "links", "shorts", "loggers", "cookies", "timezone", "canvas", "gpu", "audio"].map((name) => [name, true])),
  };
}

const listeners = [];
function area(name, first) {
  const read = () => JSON.parse(localStorage["preview-" + name] ?? "null") ?? first();
  const own = [];
  return {
    async get(keys) {
      const all = read();
      return Object.fromEntries([keys].flat().filter((key) => key in all).map((key) => [key, all[key]]));
    },
    async set(values) {
      const before = read();
      localStorage["preview-" + name] = JSON.stringify({ ...before, ...values });
      const changes = Object.fromEntries(Object.keys(values).map((key) => [key, { oldValue: before[key], newValue: values[key] }]));
      for (const listener of [...listeners, ...own]) listener(changes, name);
    },
    onChanged: { addListener: (listener) => own.push(listener) },
  };
}
const local = area("local", firstData), sessionArea = area("session", () => ({}));

let attempt = 0;
async function connectDemo() {
  const mine = ++attempt;
  await local.set({ enabled: true });
  await sessionArea.set({ status: { state: "busy" } });
  await pause(1200);
  if (mine !== attempt) return;
  const { servers, selected } = await local.get(["servers", "selected"]);
  await sessionArea.set({ status: { state: "on", message: { key: "answered", args: { ms: servers.find((s) => s.id === selected)?.ms ?? 40 } } } });
}

const demo = {
  on: connectDemo,
  async off() {
    attempt++;
    await local.set({ enabled: false });
    await sessionArea.set({ status: { state: "off" } });
  },
  async setGuard({ values }) {
    await local.set({ guard: { ...(await local.get("guard")).guard, ...values } });
  },
  async allowSite({ site, allow }) {
    const { blocker } = await local.get("blocker");
    const rest = blocker.allowed.filter((name) => name !== site);
    await local.set({ blocker: { ...blocker, allowed: allow ? [...rest, site] : rest } });
  },
  async setList({ name, value }) {
    await pause(600);
    const { blocker } = await local.get("blocker");
    await local.set({ blocker: { ...blocker, [name]: value, info: { ...blocker.info, [name]: value ? { count: LIST_SIZES[name] } : {} } } });
  },
  setStats: ({ stats }) => local.set({ stats }),
  setSites: ({ mode, sites, direct }) => local.set({ mode, sites, direct }),
  async selectServer({ id }) {
    await local.set({ selected: id });
    if ((await local.get("enabled")).enabled) await connectDemo();
  },
  async addServers({ links }) {
    const { servers, selected } = await local.get(["servers", "selected"]);
    const added = links.filter((link) => !servers.some((s) => s.link === link)).map((link) => ({ id: crypto.randomUUID(), link, ms: 61, country: "NL", checked: 1, error: null }));
    await local.set({ servers: [...servers, ...added], selected: selected ?? added[0]?.id });
  },
  async removeServer({ id }) {
    const { servers, selected } = await local.get(["servers", "selected"]);
    const rest = servers.filter((s) => s.id !== id);
    await local.set({ servers: rest, selected: selected === id ? rest[0]?.id ?? null : selected });
  },
  async restoreServer({ server, index, selected }) {
    const { servers } = await local.get("servers");
    await local.set({ servers: servers.toSpliced(index, 0, server), selected });
  },
  async probe({ ids }) {
    const { servers } = await local.get("servers");
    await sessionArea.set({ checking: ids ?? servers.map((s) => s.id) });
    await pause(900);
    await local.set({ servers: servers.map((s) => ({ ...s, ms: 30 + Math.floor(Math.random() * 40), checked: 1 })) });
    await sessionArea.set({ checking: [] });
  },
  setLog: ({ keep }) => local.set({ keepLog: keep }),
  async checkUpdates() {},
  async testNotice() {},
  async applyUpdate() {},
};

window.chrome = {
  storage: { local, session: sessionArea, onChanged: { addListener: (listener) => listeners.push(listener) } },
  runtime: {
    id: "preview",
    getManifest: () => MANIFEST,
    reload: () => location.reload(),
    sendMessage: async (message) => { await demo[message.cmd](message); return { ok: true }; },
  },
  tabs: { query: async () => [{ id: 1, url: "https://example.com/" }], create: ({ url }) => window.open(url.replace("https://0xdeadca7.github.io/VLESS-VPN/", "/"), "_blank", "noopener"), reload() {} },
  extension: { isAllowedIncognitoAccess: async () => true },
  i18n: { getUILanguage: () => "ru" },
};

// Подставляет выбранный на странице вариант текста.
function useVariant(messages, variants) {
  for (const [key, list] of Object.entries(variants)) {
    const texts = list[localStorage.variant ?? 0] ?? list[0];
    for (const lang of Object.keys(texts)) messages[lang][key] = texts[lang];
  }
}
