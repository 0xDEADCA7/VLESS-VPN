#!/bin/sh
# Меню установки в терминале: зависимости, их версии и то, что уже установлено.
#   --list        только показать список
#   --auto        поставить всё недостающее без вопросов
#   --uninstall   удалить Xray, посредника и расширение
#   --zip ФАЙЛ    взять Xray из скачанного архива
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

python_version() { "$1" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null; }

python_path() {  # 3.12 -> команда; "системный" -> python3
    if [ "$1" = системный ]; then have python3 && echo python3; return; fi
    if [ "$(python_version python3)" = "$1" ]; then echo python3
    elif [ "$(python_version "python$1")" = "$1" ]; then echo "python$1"
    fi
}

find_pythons() {  # версии через |
    local list= n v
    v=$(python_version python3)
    for n in 8 9 10 11 12 13 14 15; do
        if [ "$v" = "3.$n" ] || [ "$(python_version "python3.$n")" = "3.$n" ]; then list="$list|3.$n"; fi
    done
    echo "${list#|}"
}

offer_pythons() {  # версии, которые есть в репозитории
    local list= n v
    if [ "$PM" = apt-get ]; then
        v=$(apt-cache policy python3 2>/dev/null | sed -n 's/.*Candidate: *\([0-9]*\.[0-9]*\).*/\1/p')
        [ -n "$v" ] && list="|$v"
        for n in 12 13 14; do
            [ "$v" != "3.$n" ] && apt-cache show "python3.$n" >/dev/null 2>&1 && list="$list|3.$n"
        done
    fi
    [ -z "$list" ] && [ -n "$PM" ] && list="|системный"
    echo "${list#|}"
}

xray_version() { [ -x "$TARGET/xray" ] && "$TARGET/xray" version 2>/dev/null | sed -n '1s/^Xray \([^ ]*\).*/\1/p'; }

host_version() {
    [ -f "$CONFIG/google-chrome/NativeMessagingHosts/com.vless_ext.host.json" ] && cat "$TARGET/version.txt" 2>/dev/null
}

find_browsers() {
    local list= c path text major
    for c in google-chrome google-chrome-stable chromium chromium-browser microsoft-edge brave-browser; do
        path=$(command -v "$c") || continue
        # В snap и flatpak посредник не запускается; chromium-browser в Ubuntu ведёт в snap.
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
    # Старая версия Xray или посредника не предлагается, только текущая.
    [ "$5" = 1 ] && all=$3
    VERSIONS[i]=$all; VERSION[i]=${all%%|*}
    default_check "$i"
}

collect() {
    local pythons offered browsers browser
    pythons=$(find_pythons); offered=$(offer_pythons)
    [ -n "$pythons" ] && [ "$offered" = системный ] && offered=
    browsers=$(find_browsers); browser=$(offer_browser)
    case "$browsers" in *"$browser "[0-9]*) browser= ;; esac
    add python "Python" "$offered" "$pythons" 0
    add xray "Xray" "$(sed -n 's/^VERSION = "v\(.*\)"$/\1/p' "$HERE/install.py")" "$(xray_version)" 1
    add host "Посредник и расширение" \
        "$(sed -n 's/.*"version": "\(.*\)".*/\1/p' "$HERE/extension/manifest.json")" "$(host_version)" 1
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
    if [ "$any" = 0 ]; then echo "Ничего не выбрано."
    elif [ "${CHECKED[1]}${CHECKED[2]}" != 00 ] && [ "${CHECKED[0]}" = 0 ] && ! installed 0; then
        echo "Нужен Python: отметьте его или выберите установленную версию."
    fi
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

install_python() {
    local package=python3
    if [ "$PM" = pacman ]; then package=python
    elif [ "$1" != системный ] && ! apt-cache policy python3 2>/dev/null | grep -q "Candidate: *$1\."; then package="python$1"
    fi
    install_packages "$package"
}

install_browser() {
    [ "$1" = Chromium ] && { install_packages chromium; return; }
    local dir url=https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb status
    dir=$(mktemp -d) || return 1
    echo "Скачиваю Google Chrome с dl.google.com…"
    if have curl; then curl -fL -o "$dir/chrome.deb" "$url"; else wget -O "$dir/chrome.deb" "$url"; fi \
        && chmod 755 "$dir" && install_packages "$dir/chrome.deb"
    status=$?
    rm -rf "$dir"
    return $status
}

install_all() {
    local failed= py i
    if [ "${CHECKED[0]}" = 1 ]; then
        printf '\n== Python %s\n' "${VERSION[0]}"
        install_python "${VERSION[0]}"
        [ -n "$(python_path "${VERSION[0]}")" ] || failed="$failed\n  Python ${VERSION[0]}"
    fi
    if [ "${CHECKED[3]}" = 1 ]; then
        printf '\n== %s\n' "${VERSION[3]}"
        install_browser "${VERSION[3]}" || failed="$failed\n  ${VERSION[3]}"
    fi
    py=$(python_path "${VERSION[0]}")
    for i in 1 2; do  # посредник последним: он печатает, что делать дальше
        [ "${CHECKED[$i]}" = 1 ] || continue
        printf '\n== %s\n' "${NAME[$i]}"
        if [ -z "$py" ]; then failed="$failed\n  ${NAME[$i]} (нет Python)"
        else "$py" "$HERE/install.py" --only "${ID[$i]}" "$@" || failed="$failed\n  ${NAME[$i]}"; fi
    done
    [ -z "$failed" ] && return 0
    printf "\nНе установлено:$failed\n"
    return 1
}

mode=menu
pass=()
for a in "$@"; do
    case "$a" in
        --list|--auto) mode=${a#--} ;;
        --uninstall) exec python3 "$HERE/install.py" --uninstall ;;
        *) pass+=("$a") ;;
    esac
done

echo "Проверяю, что уже установлено..."
collect
case "$mode" in
    list) for i in "${!ID[@]}"; do print_row "$i" ' '; done; exit 0 ;;
    auto)
        why=$(problem)
        [ "$why" = "Ничего не выбрано." ] && { echo "Всё уже установлено."; exit 0; }
        [ -n "$why" ] && { echo "$why"; exit 1; } ;;
    menu) menu || { echo "Отменено."; exit 0; } ;;
esac
install_all ${pass[@]+"${pass[@]}"}
