// Последний в наборе: miner.js и watch.js уже слушают, relay.js может назвать имя события.
document.dispatchEvent(new CustomEvent("vless-ready"));
