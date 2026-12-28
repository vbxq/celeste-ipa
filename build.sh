#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
IPA_IN="$(realpath -m "${1:-$ROOT/Discord.ipa}")"
IPA_OUT="$(realpath -m "${2:-$ROOT/Celeste.ipa}")"
# an android Discord.apk, for the sounds and fonts the app store only delivers to its own installations
ANDROID="${ANDROID:-$ROOT/Discord.apk}"
# the script of the android app too: beside this file, else the one of its newest release
SCRIPT="${SCRIPT:-$ROOT/celeste.js}"
[ -f "$SCRIPT" ] || SCRIPT="https://github.com/vbxq/celeste-patcher/releases/latest/download/celeste.js"
# the share sheet, the screen broadcast and the lock screen only work with an app group of a paid apple team
EXTENSIONS="${EXTENSIONS:-0}"
EXTRACTED="${EXTRACTED:-$ROOT/discord-extracted}"
DYLIB_NAME="CelestePatch.dylib"
DYLIB="$ROOT/CelestePatch/$DYLIB_NAME"
# Frameworks/ is signed by every sideloader, a loose dylib at the bundle root is not always
DYLIB_LOAD="@executable_path/Frameworks/$DYLIB_NAME"
MACHO_CHECK="$ROOT/tools/macho_check.py"

[ -f "$IPA_IN" ] || { echo "missing $IPA_IN"; exit 1; }
command -v ldid >/dev/null || { echo "missing ldid, run bootstrap.sh"; exit 1; }
command -v zstd >/dev/null || { echo "missing zstd"; exit 1; }

export IPHONEOS_SDK="${IPHONEOS_SDK:-$HOME/theos/sdks/iPhoneOS16.5.sdk}"
if [ -d "$IPHONEOS_SDK" ]; then
    make -C "$ROOT/CelestePatch" clean all
else
    echo "no SDK (bootstrap.sh brings it): using the $DYLIB_NAME of the repository"
fi

rm -rf "$EXTRACTED"
mkdir -p "$EXTRACTED"
unzip -q "$IPA_IN" 'Payload/*.app/*' -d "$EXTRACTED"

APP_DIR=$(find "$EXTRACTED/Payload" -maxdepth 1 -type d -name '*.app' | head -1)
[ -n "$APP_DIR" ] || { echo "no .app in Payload"; exit 1; }
BINARY="$APP_DIR/$(basename "$APP_DIR" .app)"
[ -f "$BINARY" ] || { echo "no main binary"; exit 1; }

python3 "$MACHO_CHECK" "$APP_DIR"

if [ -f "$SCRIPT" ]; then cp "$SCRIPT" "$APP_DIR/celeste.js"; else curl -fsSL "$SCRIPT" -o "$APP_DIR/celeste.js"; fi
grep -q 'celeste-script:[0-9]' "$APP_DIR/celeste.js" || { echo "$SCRIPT has no number, it is older than this app"; exit 1; }

OPTIONS=()
if [ -f "$ANDROID" ]; then OPTIONS+=(--android "$ANDROID"); fi
if [ "$EXTENSIONS" = 1 ]; then OPTIONS+=(--extensions); fi
python3 "$ROOT/tools/resources.py" "$APP_DIR" ${OPTIONS[@]+"${OPTIONS[@]}"}

mkdir -p "$APP_DIR/Frameworks"
cp "$DYLIB" "$APP_DIR/Frameworks/$DYLIB_NAME"
"$ROOT/tools/insert_dylib.py" --strip-codesig --inplace "$DYLIB_LOAD" "$BINARY"

find "$APP_DIR" \( -name _CodeSignature -o -name embedded.mobileprovision -o -name .DS_Store \) -prune -exec rm -rf {} +

# discord's own entitlements name its team: with them the keychain and the shared folder would be discord's
sign() {
    local ents
    ents="$(mktemp)"
    python3 - "$2" > "$ents" <<'PY'
import plistlib, sys
sys.stdout.buffer.write(plistlib.dumps({
    "application-identifier": "CELESTE000." + sys.argv[1],
    "com.apple.security.application-groups": ["group.gg.celeste.app.sharedfolder"],
}))
PY
    ldid -S"$ents" "$1"
    rm -f "$ents"
}

find "$APP_DIR/Frameworks" -maxdepth 2 -type f -print0 | while IFS= read -r -d '' FILE; do
    if [ "$(head -c 4 "$FILE" | od -An -tx1 | tr -d ' \n')" = cffaedfe ]; then ldid -S "$FILE"; fi
done
for EXT in "$APP_DIR/PlugIns"/*.appex; do
    [ -d "$EXT" ] || continue
    NAME="$(basename "$EXT" .appex)"
    # without the patch an extension would show discord the account of celeste
    "$ROOT/tools/insert_dylib.py" --strip-codesig --inplace "@executable_path/../../Frameworks/$DYLIB_NAME" "$EXT/$NAME"
    sign "$EXT/$NAME" "gg.celeste.app.$NAME"
done
sign "$BINARY" gg.celeste.app

python3 "$MACHO_CHECK" --require-dylib "$DYLIB_LOAD" "$APP_DIR"

rm -f "$IPA_OUT"
( cd "$EXTRACTED" && zip -qr -X "$IPA_OUT" Payload )
python3 "$ROOT/tools/source.py" "$IPA_OUT"
echo "built $IPA_OUT ($(stat -c '%s' "$IPA_OUT") bytes)"
