<p align="center">
  <img src="docs/images/banner.png" alt="VLESS VPN: VPN, ad blocking and tracking protection in a single browser extension">
</p>

<p align="center">
  <a href="https://github.com/0xDEADCA7/VLESS-VPN/releases/latest"><img src="https://img.shields.io/github/v/release/0xDEADCA7/VLESS-VPN?style=flat-square&label=version&color=1f45ff" alt="Latest version"></a>
  <a href="https://github.com/0xDEADCA7/VLESS-VPN/actions/workflows/build.yml"><img src="https://img.shields.io/github/actions/workflow/status/0xDEADCA7/VLESS-VPN/build.yml?branch=main&style=flat-square&label=build" alt="Build status"></a>
  <img src="https://img.shields.io/badge/Windows%20%7C%20Linux-5a6072?style=flat-square" alt="Windows and Linux">
  <img src="https://img.shields.io/badge/Chrome%20%7C%20Edge%20%7C%20Brave%20%7C%20Firefox-5a6072?style=flat-square" alt="Chrome, Edge, Brave and Firefox">
</p>

<p align="center"><b>English</b> · <a href="README.ru.md">Русский</a></p>

<p align="center">
  <a href="#download">Download</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#features">Features</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#documentation">Documentation</a>
</p>

---

**VLESS VPN** routes browser traffic through your server, blocks ads, and makes it harder for websites to learn
your IP address or fingerprint your browser. It is powered by [Xray](https://github.com/XTLS/Xray-core), needs no
administrator rights, and leaves other programs untouched.

> [!NOTE]
> No servers are included. You need a server link: your own or one from a VPN provider.

## Download

| System | File |
|---|---|
| Windows 10 and 11 | [VLESS-VPN-Setup.exe](https://github.com/0xDEADCA7/VLESS-VPN/releases/latest/download/VLESS-VPN-Setup.exe) |
| Linux x64 | [VLESS-VPN-x86_64.AppImage](https://github.com/0xDEADCA7/VLESS-VPN/releases/latest/download/VLESS-VPN-x86_64.AppImage) |
| Linux arm64 | [VLESS-VPN-aarch64.AppImage](https://github.com/0xDEADCA7/VLESS-VPN/releases/latest/download/VLESS-VPN-aarch64.AppImage) |

The extension, the command relay, and Xray are bundled. Older versions and checksums are in [Releases](https://github.com/0xDEADCA7/VLESS-VPN/releases).

## Quick start

1. **Run the file.** On Windows, click «Установить» (Install). On Linux, make it executable first: `chmod +x VLESS-VPN-*.AppImage`.
2. **Load the extension.** Open `chrome://extensions`, turn on **Developer mode**, click **Load unpacked**, and
   select the folder shown by the installer.
3. **Add a server.** Paste the link into the extension window and press the round button.

The installer is currently in Russian only. The extension itself is available in English and Russian.

<details>
<summary><b>Firefox</b></summary>

Steps 1 and 3 are the same. Instead of step 2, open `about:debugging#/runtime/this-firefox`, click **Load Temporary
Add-on**, and select the file shown on the installer's Firefox tab.

The extension is not signed by Mozilla, so regular Firefox removes it on restart, along with your servers.
[Permanent installation](docs/install.md#firefox) (in Russian).

</details>

<details>
<summary><b>Windows warns about an unknown publisher</b></summary>

The file has no paid code-signing certificate. Click **More info**, then **Run anyway**. It is built by
[GitHub Actions](https://github.com/0xDEADCA7/VLESS-VPN/actions) from the code in this repository, and its checksum is
published next to it in Releases.

</details>

## Features

<table>
  <tr>
    <th width="33%">VPN</th>
    <th width="33%">Blocking</th>
    <th width="33%">Security</th>
  </tr>
  <tr>
    <td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/vpn-dark.png"><img src="docs/images/vpn.png" alt="VPN tab: connection and server list"></picture></td>
    <td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/blocking-dark.png"><img src="docs/images/blocking.png" alt="Blocking tab: statistics and lists"></picture></td>
    <td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/security-dark.png"><img src="docs/images/security.png" alt="Security tab: protection switches"></picture></td>
  </tr>
</table>

**VPN**
- The whole browser, all sites except selected ones, or selected sites only
- Server list with country and latency, one-click switching
- If the connection drops, sites stop loading instead of bypassing the VPN
- Bypassing blocks without a server: does not work with every provider and does not hide your IP

**Blocking**
- Ads, trackers, malware, and scam sites, based on [HaGeZi](https://github.com/hagezi/dns-blocklists) lists
- Your own list by URL, per-site exceptions, weekly statistics

**Security**
- **IP address:** WebRTC leaks, IP loggers, invisible pixels
- **Browser fingerprint:** Canvas, WebGL, graphics card and its cache, processor class, audio, time zone
- **Tracking:** third-party cookies, tracking parameters in links
- **Computer:** port and local network scanning, hidden mining
- **Short links:** see the final address before you visit it, even through a chain of shorteners

**Interface**
- Light, dark, and terminal themes, English and Russian
- Notifications when the VPN drops or a site does something suspicious
- Updates from GitHub, automatic if you choose

### Protocols

| Protocol | Transport and security |
|---|---|
| VLESS, Trojan | TCP, WebSocket, gRPC, HTTPUpgrade, XHTTP; Reality or TLS |
| Hysteria 2 | QUIC, salamander obfuscation |
| Shadowsocks | AES-GCM, ChaCha20, 2022 ciphers |
| SOCKS5, HTTP, HTTPS | Plain proxies. SOCKS5 and HTTP do not encrypt traffic |

Link formats and limitations: [docs/protocols.md](docs/protocols.md) (in Russian).

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/scheme-dark.png">
  <img src="docs/images/scheme.png" alt="Control: extension, command relay, Xray. Traffic: browser, Xray, VPN server, websites.">
</picture>

The server connection is handled by [Xray](https://github.com/XTLS/Xray-core), because browsers do not support VLESS,
Trojan, or Hysteria 2. Extensions are not allowed to launch programs, so Xray is started and stopped by the command
relay, a small Rust program.

1. The extension sends the server link to the relay over Native Messaging.
2. The relay builds a configuration from the link and starts Xray with it. The configuration is passed through stdin
   and is never written to disk. Xray opens a proxy on `127.0.0.1` with a random port and password.
3. The extension sets this proxy in the browser: HTTP in Chrome, SOCKS5 in Firefox. From then on, traffic goes from the
   browser straight to Xray, bypassing the extension and the relay.
4. Xray sends the traffic to the server using the protocol from the link, and the server connects to websites.

When you turn the VPN off, the extension removes the proxy and the relay shuts Xray down.

## Limitations

- Only the browser goes through the VPN, not the whole system.
- Incognito windows bypass the VPN until you allow the extension to run in them.
- Server links are stored in the browser profile without encryption.
- Fingerprint protection makes you harder to recognize, but does not replace Tor Browser.

The project collects no data and runs no servers of its own.

## Documentation

The guides are currently in Russian.

| Guide | Contents |
|---|---|
| [Installation](docs/install.md) | Windows, Linux, Firefox, updating, removal, troubleshooting |
| [Usage](docs/usage.md) | All features and settings |
| [Protocols](docs/protocols.md) | Link formats |
| [Development](docs/development.md) | Architecture, building, tests, releases |

## Building

You need [Rust](https://rustup.rs) and Python 3.8 or newer. On Linux, also `musl-tools`, `squashfs-tools`, and the
musl target for Rust, for example `rustup target add x86_64-unknown-linux-musl`.

```sh
git clone https://github.com/0xDEADCA7/VLESS-VPN.git
cd VLESS-VPN
python build.py
```

The results appear in the `dist` folder. Every change is built and tested on Windows and Linux.

## Feedback

Report bugs and suggest ideas in [Issues](https://github.com/0xDEADCA7/VLESS-VPN/issues). Before posting, remove server
links and `xray.log` contents from text and screenshots: they contain passwords and website addresses.

## Licenses

Third-party components and their licenses: [THIRD_PARTY.md](THIRD_PARTY.md).
