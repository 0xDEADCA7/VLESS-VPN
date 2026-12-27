// Прокси в Chrome: настройки хранит сам браузер. Для Firefox то же делает firefox/proxy.js.
const LOCAL = ["<local>", "localhost", "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"];
const WEBRTC_CLOSED = "disable_non_proxied_udp";
const tried = new Set(); // запросы, на которые пароль уже дали

// У IP-адресов и имён без точки поддоменов нет.
const withSubdomains = (site) => (/^[\d.]+$|^\[|^[^.]+$/.test(site) ? [site] : [site, "*." + site]);

// Браузер запоминает пароль прокси после первого удачного ответа. Поэтому первый запрос через
// новый прокси делаем сами, а остальные пока не пускаем. Иначе запрос, о котором браузер
// расширению не сообщил, показал бы пользователю окно «Войти» с именем и паролем.
const FIRST = "vless-ext.invalid"; // на этот адрес отвечает сам Xray, см. build_config в links.rs
async function prepareProxy() {
  const current = session;
  const { levelOfControl } = await chrome.proxy.settings.get({});
  // При смене сервера напрямую ничего уйти не должно, при включении всё и так шло напрямую.
  const rest = levelOfControl === "controlled_by_this_extension" ? "PROXY 127.0.0.1:1" : "DIRECT";
  const data = `function FindProxyForURL(url, host) { return host === "${FIRST}" ? "PROXY 127.0.0.1:${current.port}" : "${rest}"; }`;
  await chrome.proxy.settings.set({ value: { mode: "pac_script", pacScript: { mandatory: true, data } }, scope: "regular" });
  // Новые настройки доходят до сети не мгновенно.
  for (let i = 0; i < 20 && session === current && !current.learned; i++) {
    const request = fetch(`http://${FIRST}/`, { mode: "no-cors", cache: "no-store", signal: AbortSignal.timeout(2000) }).catch(() => {});
    // Ответа ждать не нужно, хватит того, что браузер получил пароль.
    const passed = new Promise((done) => { current.onLearned = () => setTimeout(done, 150); });
    await Promise.race([request, passed]);
    if (!current.learned) await new Promise((done) => setTimeout(done, 50));
  }
}

// mode: "all" все сайты через VPN, "list" только sites, "except" все, кроме direct.
async function applyProxy() {
  const { mode = "all", sites, direct } = await chrome.storage.local.get(["mode", "sites", "direct"]);
  let value;
  if (mode === "list") {
    const list = JSON.stringify(parseSites(sites));
    value = {
      mode: "pac_script",
      pacScript: {
        mandatory: true,
        data: `function FindProxyForURL(url, host) {
          var list = ${list};
          host = host.toLowerCase();
          for (var i = 0; i < list.length; i++) {
            if (host === list[i] || dnsDomainIs(host, "." + list[i])) return "PROXY 127.0.0.1:${session.port}";
          }
          return "DIRECT";
        }`,
      },
    };
  } else {
    value = {
      mode: "fixed_servers",
      rules: {
        singleProxy: { scheme: "http", host: "127.0.0.1", port: session.port },
        bypassList: mode === "except" ? [...LOCAL, ...parseSites(direct).flatMap(withSubdomains)] : LOCAL,
      },
    };
  }
  await chrome.proxy.settings.set({ value, scope: "regular" });
}

const clearProxy = () => chrome.proxy.settings.clear({ scope: "regular" });
const proxyTaken = async () => (await chrome.proxy.settings.get({})).levelOfControl !== "controlled_by_this_extension";

function onProxyAuth(details, done) {
  const answer = async () => {
    if (!details.isProxy || details.challenger.host !== "127.0.0.1") return {};
    if (session?.port !== details.challenger.port) await pending;
    if (!session || details.challenger.port !== session.port) return { cancel: true };
    if (tried.has(details.requestId)) return { cancel: true };
    tried.add(details.requestId);
    session.learned = true;
    session.onLearned?.();
    return { authCredentials: { username: session.user, password: session.password } };
  };
  answer().then(done);
}
chrome.webRequest.onAuthRequired.addListener(onProxyAuth, { urls: ["<all_urls>"] }, ["asyncBlocking"]);

const forget = (d) => tried.delete(d.requestId);
chrome.webRequest.onCompleted.addListener(forget, { urls: ["<all_urls>"] });
chrome.webRequest.onErrorOccurred.addListener(forget, { urls: ["<all_urls>"] });
