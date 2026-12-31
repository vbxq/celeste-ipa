#!/usr/bin/env bash
# the files of a release: release.sh DISCORD.ipa ANDROID_BASE.apk celeste.js NEW_FOLDER
# then: python3 signed/release.py publish ios "$(cat VERSION)" NEW_FOLDER send
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
IPA="$(realpath "$1")"; BASE="$(realpath "$2")"; SCRIPT="$(realpath "$3")"; OUT="$(realpath -m "$4")"
VERSION="$(cat "$ROOT/VERSION")"; NAME="celeste-ios-$VERSION"
[ -z "$(git -C "$ROOT" status --porcelain --untracked-files=no)" ] || { echo "not committed"; exit 1; }
python3 "$ROOT/tests/signed_test.py"
mkdir "$OUT"
WORK="$(mktemp -d)"
trap 'python3 -c "import shutil, sys; shutil.rmtree(sys.argv[1])" "$WORK"' EXIT
mkdir "$WORK/$NAME"
git -C "$ROOT" archive HEAD | tar -x -C "$WORK/$NAME"
cp "$SCRIPT" "$WORK/$NAME/celeste.js"
(cd "$WORK" && zip -qrX "$OUT/$NAME.zip" "$NAME")
# played as somebody who has no SDK: the patch of the repository is the one that goes in
cp "$BASE" "$WORK/$NAME/Discord.apk"
IPHONEOS_SDK=/none "$WORK/$NAME/build.sh" "$IPA" "$OUT/Celeste.ipa"
python3 "$WORK/$NAME/tests/ipa_test.py" "$OUT/Celeste.ipa"
cp "$WORK/$NAME/source.json" "$OUT/source.json"
ls -la "$OUT"
