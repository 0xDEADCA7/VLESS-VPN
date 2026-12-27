// Список серверов: { id, link, ms, country, error, checked }. Меняет его только
// фоновый процесс и по очереди, чтобы проверки не затирали правки пользователя.
let serverQueue = Promise.resolve();

function updateServers(change) {
  const job = async () => {
    let { servers, selected, link } = await chrome.storage.local.get(["servers", "selected", "link"]);
    // До версии 0.5 была одна ссылка в поле link.
    servers ??= link ? [{ id: "1", link }] : [];
    const state = { servers, selected: selected ?? servers[0]?.id ?? null };
    const result = change(state);
    await chrome.storage.local.set(state);
    if (link) await chrome.storage.local.remove("link");
    return result;
  };
  const done = serverQueue.then(job);
  serverQueue = done.catch(() => {});
  return done;
}

async function selectedServer() {
  await serverQueue;
  const { servers = [], selected } = await chrome.storage.local.get(["servers", "selected"]);
  return servers.find((s) => s.id === selected);
}

const patchServer = (id, values) => updateServers(({ servers }) => {
  const server = servers.find((s) => s.id === id);
  if (server) Object.assign(server, values);
});

const checking = new Set();
const saveChecking = () => chrome.storage.session.set({ checking: [...checking] });

async function probeServer(server) {
  if (checking.has(server.id)) return;
  checking.add(server.id);
  await saveChecking();
  try {
    const reply = await ask({ cmd: "probe", link: server.link });
    if (reply.type === "error") throw fail(reply.code, { detail: reply.detail });
    if (!reply.ok) throw noAnswer(reply);
    const values = { ms: reply.ms, error: null, checked: Date.now() };
    if (reply.country) values.country = reply.country;
    await patchServer(server.id, values);
  } catch (e) {
    // Приложение закрыли посреди проверки: прежний результат ещё годится.
    if (e.info?.key !== "host_gone") await patchServer(server.id, { ms: null, error: describe(e), checked: Date.now() });
  } finally {
    checking.delete(server.id);
    await saveChecking();
  }
}

async function probeServers(ids) {
  await serverQueue;
  const { servers = [] } = await chrome.storage.local.get("servers");
  await Promise.all(servers.filter((s) => !ids || ids.includes(s.id)).map(probeServer));
  await closeHostIfIdle();
}

const serverCommands = {
  async addServers({ links }) {
    const ids = await updateServers((state) => {
      const added = [];
      for (const link of links) {
        let server = state.servers.find((s) => s.link === link);
        if (!server) state.servers.push(server = { id: crypto.randomUUID(), link });
        added.push(server.id);
      }
      if (!state.servers.some((s) => s.id === state.selected)) state.selected = added[0];
      return added;
    });
    probeServers(ids);
  },
  async selectServer({ id }) {
    await cancelConnect();
    await updateServers((state) => { state.selected = id; });
    const { enabled } = await chrome.storage.local.get("enabled");
    if (enabled) await connect(); // на время переключения прокси остаётся, напрямую ничего не уйдёт
  },
  async removeServer({ id }) {
    await updateServers((state) => {
      state.servers = state.servers.filter((s) => s.id !== id);
      if (state.selected === id) state.selected = state.servers[0]?.id ?? null;
    });
  },
  // Отмена удаления: сервер возвращается на прежнее место.
  restoreServer: ({ server, index, selected }) => updateServers((state) => {
    if (!state.servers.some((s) => s.id === server.id)) state.servers.splice(index, 0, server);
    if (selected === server.id) state.selected = selected;
  }),
  probe: ({ ids }) => probeServers(ids),
};

chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  const command = serverCommands[msg.cmd];
  if (!command) return;
  command(msg).then(() => reply({ ok: true }), (e) => reply({ error: describe(e) }));
  return true;
});

saveChecking();
updateServers(() => {}); // перенос ссылки из прежней версии
