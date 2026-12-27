#!/bin/sh
# VLESS VPN, установщик в одном файле. Запуск: sh vless-vpn-linux-x64.sh
# Дальше строки __FILES__ идёт архив, он распаковывается во временную папку.
dir=$(mktemp -d) || exit 1
trap 'rm -rf "${dir:?}"' EXIT
trap 'exit 1' INT TERM HUP
line=$(awk '/^__FILES__$/ { print NR + 1; exit }' "$0")
tail -n "+$line" "$0" | tar -xzf - -C "$dir" || { echo "Файл повреждён, скачайте его ещё раз." >&2; exit 1; }
sh "$dir/install.sh" "$@"
exit $?
__FILES__
