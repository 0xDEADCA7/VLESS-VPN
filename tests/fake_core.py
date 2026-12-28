"""Заглушка вместо Xray: читает конфигурацию из stdin и слушает указанный порт."""
import json, socket, sys

config = json.load(sys.stdin)
s = socket.socket()
s.bind(("127.0.0.1", config["inbounds"][0]["port"]))
s.listen()
print("from tcp:127.0.0.1 accepted tcp:secret.example:443", flush=True)  # так Xray записывает открытые сайты
while True:
    s.accept()[0].close()
