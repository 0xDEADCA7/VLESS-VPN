// Разбор ссылок на серверы для показа в списке. Полную проверку делает приложение (app/src/links.rs).
const PROTOCOLS = {
  vless: "", trojan: "Trojan", ss: "Shadow\u00ADsocks", hysteria2: "Hysteria 2", hy2: "Hysteria 2",
  socks: "SOCKS5", socks5: "SOCKS5", socks5h: "SOCKS5", http: "HTTP", https: "HTTPS",
};
const DEFAULT_PORTS = { hysteria2: "443", hy2: "443", socks: "1080", socks5: "1080", socks5h: "1080" };
const TRANSPORT_NAMES = { tcp: "TCP", raw: "TCP", ws: "WS", grpc: "gRPC", httpupgrade: "HTTPUpgrade", xhttp: "XHTTP" };
const SECURITY_NAMES = { tls: "TLS", reality: "Reality" };

// Обычный TCP не пишем, если есть защита: «Reality» вместо «TCP Reality».
const typeName = (transport, security) =>
  !security ? transport : transport === "TCP" ? security : `${transport} ${security}`;

// Особый «сервер»: обход блокировок напрямую, см. host/links.py.
const BYPASS_LINK = "bypass://tls";

const isWebLink = (link) => /^https?:/i.test(link);

function fromBase64(text) {
  try { return atob(decodeURIComponent(text).replaceAll("-", "+").replaceAll("_", "/")); } catch { return ""; }
}

function parseLink(link) {
  if (link === BYPASS_LINK) return { name: "bypass", address: "", type: "bypass" }; // названия переводит окно
  // Режем по порядку: в названии и параметрах бывают «@», «/» и «?».
  const [, scheme, main, query = "", hash = ""] = link.match(/^([a-z0-9]+):\/\/([^?#]*)(?:\?([^#]*))?(?:#(.*))?$/is) ?? [];
  const kind = scheme?.toLowerCase();
  if (!(kind in PROTOCOLS)) return null;
  // Старый вид Shadowsocks: ss://base64(всё)
  const rest = kind === "ss" && !main.includes("@") ? fromBase64(main) || fromBase64(main.replace(/\/$/, "")) : main;
  const at = rest.lastIndexOf("@");
  const [, host, port = DEFAULT_PORTS[kind], path = ""] = rest.slice(at + 1).match(/^(\[[\da-f:.]+\]|[^\s[\]:/]+)(?::([^/]+))?(\/.*)?$/i) ?? [];
  const number = kind.startsWith("hy") ? port?.split(/[,-]/)[0] : port; // «443,20000-30000»
  if (!host || !/^\d{1,5}$/.test(number) || +number < 1 || +number > 65535) return null;
  if (isWebLink(link) ? path.length > 1 : !kind.startsWith("socks") && at < 1) return null;

  let name = hash;
  try { name = decodeURIComponent(name); } catch { /* оставляем как есть */ }
  const params = new URLSearchParams(query);
  const transport = (params.get("type") || "tcp").toLowerCase();
  const security = SECURITY_NAMES[(params.get("security") || "").toLowerCase()];
  const shown = TRANSPORT_NAMES[transport] || transport;
  return {
    name: name.trim() || host.replace(/[[\]]/g, "").toLowerCase(),
    address: `${host.toLowerCase()}:${+number}`,
    type: kind === "vless" ? typeName(shown, security)
      : kind === "trojan" && shown !== "TCP" ? `Trojan ${shown}` : PROTOCOLS[kind],
  };
}

// В тексте может быть несколько ссылок. В названиях встречаются пробелы и адреса сайтов,
// поэтому http:// начинает новую ссылку только с новой строки.
const splitLinks = (text) => text.trim()
  .split(/\s*\n\s*(?=[a-z0-9]+:\/\/)|\s+(?=(?:vless|trojan|ss|hysteria2|hy2|socks5?h?):\/\/)/i)
  .map((s) => s.trim()).filter(Boolean);
