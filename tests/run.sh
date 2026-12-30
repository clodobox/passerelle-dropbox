#!/bin/bash
# Runs every test on a fake local "Dropbox". Needs root (small tmpfs disk + FUSE), Xvfb, openbox,
# ImageMagick, dbus and an rclone (from the installed package or in PATH).
# Screenshots are written to $SHOTS.
cd "$(dirname "$0")/.." || exit 1
PY=${PYTHON:-/usr/bin/python3}; export SHOTS=${SHOTS:-$(mktemp -d)}; mkdir -p "$SHOTS"
export GTK_THEME=Adwaita LANG=C.UTF-8 PASSERELLE_LANG=${PASSERELLE_LANG:-fr} PYTHONDONTWRITEBYTECODE=1
unset XDG_CONFIG_HOME XDG_CACHE_HOME XDG_DATA_HOME   # each test gets its own HOME
failed=0
BIN=$(mktemp -d); mkdir "$BIN/browser" "$BIN/none"; export NOBROWSER=$BIN/none
printf '#!/bin/sh\nsleep 1\nexec curl -sL --noproxy 127.0.0.1 "$1" >/dev/null\n' > "$BIN/browser/xdg-open"
printf '#!/bin/sh\nexit 0\n' > "$BIN/none/xdg-open"; chmod +x "$BIN"/*/xdg-open

check() {   # name, text expected on success, command...
    local name=$1 want=$2 out; shift 2
    out=$(HOME=${TESTHOME:-$(mktemp -d)} timeout 280 "$@" 2>&1 | grep -v "dbus-daemon\|dconf\|SpiReg\|GLib-GIO-WARN")
    if grep -q "$want" <<<"$out" && ! grep -q "ECHEC\|Traceback" <<<"$out"; then echo "PASS  $name"
    else echo "FAIL  $name"; echo "$out"; failed=1; fi
}

check "translations" "texts" $PY tests/test_langue.py

$PY tests/oauth.py & OAUTH=$!
login=(env PATH="$BIN/browser:$PATH" NO_PROXY=127.0.0.1 no_proxy=127.0.0.1
       RCLONE_DROPBOX_AUTH_URL=http://127.0.0.1:9988/a RCLONE_DROPBOX_TOKEN_URL=http://127.0.0.1:9988/t)
check "engine" "TOUT OK" "${login[@]}" $PY tests/moteur_test.py

export DISPLAY=:${DISPLAY_NUMBER:-81}
Xvfb $DISPLAY -screen 0 1000x760x24 >/dev/null 2>&1 & XVFB=$!; sleep 1
openbox >/dev/null 2>&1 & WM=$!
check "sign-in window" "CONNEXION OK" "${login[@]}" dbus-run-session $PY tests/connexion_test.py
check "upgrade from 1.3" "MIGRATION OK" $PY tests/migration_test.py
check "single tray icon" "ICONE OK" dbus-run-session $PY tests/icone_test.py
check "language switch" "LANGUE OK" dbus-run-session $PY tests/changement_langue_test.py
check "files, streaming, copies" "UI OK" dbus-run-session $PY tests/ui_test.py
TESTHOME=$(mktemp -d); mount -t tmpfs -o size=400M tmpfs "$TESTHOME" || exit 1
NUAGE=$(mktemp -d) check "offline folders, cache, full disk" "^FIN" dbus-run-session $PY tests/local_test.py
kill $OAUTH $XVFB $WM
umount -l "$TESTHOME"
echo "Screenshots: $SHOTS"
exit $failed
