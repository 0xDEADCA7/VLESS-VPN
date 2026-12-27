#!/bin/sh
# Меню установки в терминале: что поставить и что уже установлено. Лежит внутри vless-vpn-linux-*.sh.
#   --list        только показать список
#   --auto        поставить всё недостающее без вопросов
#   --uninstall   удалить Xray, приложение и расширение
[ -n "${BASH_VERSION:-}" ] || exec bash "$0" "$@"
set -u
# Без UTF-8 bash считает байты, и колонки с кириллицей съезжают.
case "${LC_ALL:-${LC_CTYPE:-${LANG:-}}}" in
    *[Uu][Tt][Ff]*) ;;
    *) export LC_ALL=C.UTF-8 ;;
esac

HERE=$(cd -- "$(dirname -- "$0")" && pwd)
TARGET="${XDG_DATA_HOME:-$HOME/.local/share}/vless-ext"
CONFIG="${XDG_CONFIG_HOME:-$HOME/.config}"
OS_RELEASE=${OS_RELEASE:-/etc/os-release}
MIN_BROWSER=123
HOST=com.vless_ext.host
BROWSERS="google-chrome chromium microsoft-edge BraveSoftware/Brave-Browser"

if [ "$(id -u)" = 0 ]; then
    echo "Запустите без sudo: установка идёт в вашу домашнюю папку." >&2
    exit 1
fi

have() { command -v "$1" >/dev/null 2>&1; }

PM=
for p in apt-get dnf pacman zypper; do
    if have "$p"; then PM=$p; break; fi
done

# ---------- Что уже установлено ----------

xray_version() { [ -x "$TARGET/xray" ] && "$TARGET/xray" version 2>/dev/null | sed -n '1s/^Xray \([^ ]*\).*/\1/p'; }

app_version() {
    [ -f "$CONFIG/google-chrome/NativeMessagingHosts/$HOST.json" ] && cat "$TARGET/version.txt" 2>/dev/null
}

find_browsers() {
    local list= c path text major
    for c in google-chrome google-chrome-stable chromium chromium-browser microsoft-edge brave-browser; do
        path=$(command -v "$c") || continue
        # В snap и flatpak приложение не запускается; chromium-browser в Ubuntu ведёт в snap.
        case "$(readlink -f "$path")" in */snap*|*flatpak*) continue ;; esac
        [ "$c" = chromium-browser ] && grep -aq /snap/bin "$path" && continue
        text=$("$c" --version 2>/dev/null | head -n 1)
        major=$(printf '%s' "$text" | sed -n 's/^[^0-9]*\([0-9][0-9]*\).*/\1/p')
        [ "${major:-0}" -ge "$MIN_BROWSER" ] || continue
        case "$c" in google*) text="Google Chrome" ;; chromium*) text=Chromium ;; microsoft*) text="Microsoft Edge" ;; brave*) text=Brave ;; esac
        case "|$list|" in *"|$text $major|"*) ;; *) list="$list|$text $major" ;; esac
    done
    echo "${list#|}"
}

offer_browser() {
    local ids
    ids=$(. "$OS_RELEASE" 2>/dev/null; echo " ${ID:-} ${ID_LIKE:-} ")
    case "$PM:$ids" in
        :*) ;;
        apt-get:" linuxmint "*) echo Chromium ;;
        apt-get:*" ubuntu "*)  # здесь пакет chromium ставит snap
            [ "$(uname -m)" = x86_64 ] && echo "Google Chrome" ;;
        *) echo Chromium ;;
    esac
}

# ---------- Список ----------
# Параллельные массивы: одна строка меню на номер.

ID=(); NAME=(); VERSIONS=(); INSTALLED=(); VERSION=(); CHECKED=(); REPEAT=()

in_list() { case "|$2|" in *"|$1|"*) return 0 ;; esac; return 1; }
installed() { [ -n "${VERSION[$1]}" ] && in_list "${VERSION[$1]}" "${INSTALLED[$1]}"; }
default_check() { if [ -z "${VERSION[$1]}" ] || installed "$1"; then CHECKED[$1]=0; else CHECKED[$1]=1; fi; }

add() {  # id, название, предлагаемые версии, установленные, можно ли ставить повторно
    local i=${#ID[@]} v all=$4 list
    IFS='|' read -ra list <<< "$3"
    for v in ${list[@]+"${list[@]}"}; do in_list "$v" "$all" || all="$all|$v"; done
    all=${all#|}
    ID[i]=$1; NAME[i]=$2; INSTALLED[i]=$4; REPEAT[i]=$5
    # Старая версия Xray или приложения не предлагается, только текущая.
    [ "$5" = 1 ] && all=$3
    VERSIONS[i]=$all; VERSION[i]=${all%%|*}
    default_check "$i"
}

collect() {
    local browsers browser
    browsers=$(find_browsers); browser=$(offer_browser)
    case "$browsers" in *"$browser "[0-9]*) browser= ;; esac
    add xray "Xray" "$(cat "$HERE/xray-version.txt")" "$(xray_version)" 1
    add app "Приложение и расширение" "$(cat "$HERE/version.txt")" "$(app_version)" 1
    add browser "Браузер" "$browser" "$browsers" 0
}

print_row() {  # номер, указатель
    local label="${NAME[$1]} ${VERSION[$1]}" mark=' ' pad
    [ "${CHECKED[$1]}" = 1 ] && mark=x
    pad=$((34 - ${#label})); [ "$pad" -lt 1 ] && pad=1
    printf '%s [%s] %s%*s ' "$2" "$mark" "$label" "$pad" ''
    if installed "$1"; then printf '\033[32mУстановлено\033[0m\n'
    elif [ -z "${VERSION[$1]}" ]; then printf '\033[33mУстановите вручную\033[0m\n'
    else printf '\033[33mНе установлено\033[0m\n'; fi
}

problem() {
    local i any=0
    for i in "${!ID[@]}"; do [ "${CHECKED[$i]}" = 1 ] && any=1; done
    [ "$any" = 1 ] || echo "Ничего не выбрано."
}

menu() {
    local at=0 message= i key rest list n
    while :; do
        printf '\033[H\033[2JУстановка VLESS VPN\n\n'
        for i in "${!ID[@]}"; do
            if [ "$i" = "$at" ]; then print_row "$i" '>'; else print_row "$i" ' '; fi
        done
        echo
        IFS='|' read -ra list <<< "${VERSIONS[$at]}"
        n=${#list[@]}
        if [ "$n" -gt 1 ]; then
            printf 'Версия:'
            for i in "${list[@]}"; do
                if [ "$i" = "${VERSION[$at]}" ]; then printf '  [%s]' "$i"; else printf '  %s' "$i"; fi
            done
            echo
        fi
        echo "Вверх/вниз: строка   влево/вправо: версия   пробел: галочка"
        echo "Enter: установить    Esc: выход"
        [ -n "$message" ] && printf '\n\033[31m%s\033[0m\n' "$message"
        message=

        IFS= read -rsn1 key || return 1
        if [ "$key" = $'\e' ]; then
            rest=
            IFS= read -rsn2 -t 0.1 rest
            [ -z "$rest" ] && return 1
            key=$rest
        fi
        case "$key" in
            '[A'|OA) at=$(((at + ${#ID[@]} - 1) % ${#ID[@]})) ;;
            '[B'|OB) at=$(((at + 1) % ${#ID[@]})) ;;
            '[C'|OC|'[D'|OD)
                [ "$n" -gt 1 ] || continue
                for i in "${!list[@]}"; do [ "${list[$i]}" = "${VERSION[$at]}" ] && break; done
                case "$key" in *C) i=$(((i + 1) % n)) ;; *) i=$(((i + n - 1) % n)) ;; esac
                VERSION[at]=${list[$i]}
                default_check "$at" ;;
            ' ')
                if [ -z "${VERSION[$at]}" ]; then message="Для этой системы установите вручную."
                elif installed "$at" && [ "${REPEAT[$at]}" = 0 ]; then message="Эта версия уже установлена."
                else CHECKED[at]=$((1 - CHECKED[at])); fi ;;
            '')
                message=$(problem)
                [ -z "$message" ] && { echo; return 0; } ;;
        esac
    done
}

# ---------- Установка ----------

root() { echo "Нужны права администратора: sudo $*"; sudo "$@"; }

install_packages() {
    case "$PM" in
        apt-get) root apt-get update && root apt-get install -y "$@" ;;
        dnf) root dnf install -y "$@" ;;
        pacman) root pacman -S --needed --noconfirm "$@" ;;
        zypper) root zypper --non-interactive install "$@" ;;
    esac
}

install_browser() {
    [ "$1" = Chromium ] && { install_packages chromium; return; }
    local dir url=https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb status
    dir=$(mktemp -d) || return 1
    echo "Скачиваю Google Chrome с dl.google.com…"
    if have curl; then curl -fL -o "$dir/chrome.deb" "$url"; else wget -O "$dir/chrome.deb" "$url"; fi \
        && chmod 755 "$dir" && install_packages "$dir/chrome.deb"
    status=$?
    rm -rf "${dir:?}"
    return $status
}

# Работающую программу нельзя перезаписать, но можно подменить: новая запустится в следующий раз.
put() { cp "$HERE/$1" "$TARGET/$1.new" && chmod 755 "$TARGET/$1.new" && mv -f "$TARGET/$1.new" "$TARGET/$1"; }

install_xray() {
    put xray || return 1
    [ -n "$(xray_version)" ] || { echo "Xray не запускается." >&2; return 1; }
}

install_app() {
    local b dir path answer
    put vless-vpn && mkdir -p "$TARGET/extension" && cp -R "$HERE/extension/." "$TARGET/extension/" || return 1
    path=$(printf '%s' "$TARGET/vless-vpn" | sed 's/[\\"]/\\&/g')
    for b in $BROWSERS; do  # браузер находит приложение по этому описанию
        dir="$CONFIG/$b/NativeMessagingHosts"
        mkdir -p "$dir" || return 1
        printf '{\n  "name": "%s",\n  "description": "VLESS VPN",\n  "path": "%s",\n  "type": "stdio",\n  "allowed_origins": ["chrome-extension://%s/"]\n}\n' \
            "$HOST" "$path" "$(cat "$HERE/extension_id.txt")" > "$dir/$HOST.json" || return 1
    done
    # До версии 0.13 вместо приложения был скрипт на Python.
    rm -f "${TARGET:?}/host.sh" "${TARGET:?}/host.py" "${TARGET:?}/links.py"
    # Спрашиваем приложение так же, как это сделает браузер: длина сообщения и само сообщение.
    answer=$(printf '\016\000\000\000{"cmd":"stop"}' | "$TARGET/vless-vpn" | tail -c +5)
    case "$answer" in *'"stopped"'*) ;; *) echo "Приложение не запускается." >&2; return 1 ;; esac
    cp "$HERE/version.txt" "$TARGET/version.txt"
}

uninstall() {  # ${имя:?} остановит скрипт, если путь вдруг окажется пустым
    local b
    for b in $BROWSERS; do rm -f "${CONFIG:?}/${b:?}/NativeMessagingHosts/${HOST:?}.json"; done
    rm -rf "${TARGET:?}"
    echo "Удалено. Само расширение уберите на странице chrome://extensions."
}

next_steps() {
    cat <<END

Готово. Остался один шаг, браузер разрешает его только вручную:
  1. Откройте chrome://extensions (в Edge edge://extensions).
  2. Включите «Режим разработчика».
  3. Нажмите «Загрузить распакованное расширение» и выберите папку:
     $TARGET/extension

Расширение уже добавлено? Тогда откройте его окно и нажмите «Применить».
END
    [ -n "$(find_browsers)" ] || printf '\nВнимание: не найден Chrome, Chromium, Edge или Brave из обычного пакета.\nИз snap и flatpak браузер обычно не может запустить приложение.\n'
}

install_all() {
    local failed= i
    mkdir -p "$TARGET" || return 1
    for i in "${!ID[@]}"; do
        [ "${CHECKED[$i]}" = 1 ] || continue
        printf '\n== %s %s\n' "${NAME[$i]}" "${VERSION[$i]}"
        "install_${ID[$i]}" "${VERSION[$i]}" || failed="$failed\n  ${NAME[$i]}"
    done
    if [ -n "$failed" ]; then printf "\nНе установлено:$failed\n"; return 1; fi
    if [ -x "$TARGET/xray" ] && [ -x "$TARGET/vless-vpn" ]; then next_steps; fi
}

mode=menu
for a in "$@"; do
    case "$a" in
        --list|--auto) mode=${a#--} ;;
        --uninstall) uninstall; exit 0 ;;
        *) echo "Неизвестный параметр: $a" >&2; exit 1 ;;
    esac
done

echo "Проверяю, что уже установлено..."
collect
case "$mode" in
    list) for i in "${!ID[@]}"; do print_row "$i" ' '; done; exit 0 ;;
    auto)
        why=$(problem)
        [ -n "$why" ] && { echo "Всё уже установлено."; exit 0; } ;;
    menu) menu || { echo "Отменено."; exit 0; } ;;
esac
install_all
