#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
TASK_DIR=$(cd "$SCRIPT_DIR/.." && pwd)
SOURCE="$SCRIPT_DIR/payload"
PYTHON_BIN=${PYTHON_BIN:-python3}
ENVIRONMENT_COPY="$TASK_DIR/environment/shared-runtime"
LAB_ASSETS="$TASK_DIR/environment/lab-assets"
VERIFIER_COPY="$TASK_DIR/tests/shared-runtime"

[[ -d "$SOURCE" ]]
if find "$SOURCE" \( -type d -name __pycache__ -o -type f -name '*.pyc' \) \
    -print -quit | grep -q .; then
    echo "generated Python bytecode must not be materialized" >&2
    exit 1
fi

rm -rf -- "$ENVIRONMENT_COPY" "$LAB_ASSETS" "$VERIFIER_COPY"
mkdir -p \
    "$ENVIRONMENT_COPY/portable-arch/docs" \
    "$LAB_ASSETS/docker" \
    "$LAB_ASSETS/fixture" \
    "$LAB_ASSETS/portable-arch" \
    "$VERIFIER_COPY"
cp -a "$SOURCE/portable-arch/docs/." \
    "$ENVIRONMENT_COPY/portable-arch/docs/"
cp -a \
    "$SOURCE/portable-arch/build-usb.sh" \
    "$SOURCE/portable-arch/profile_hash.py" \
    "$ENVIRONMENT_COPY/portable-arch/"
cp -a "$SOURCE/bumble-requirements.txt" "$LAB_ASSETS/"
cp -a "$SOURCE/docker/vwifi.patch" "$LAB_ASSETS/docker/"
cp -a "$SOURCE/fixture/ap-guest" "$LAB_ASSETS/fixture/"
cp -a "$SOURCE/fixture/guest-fixed" "$LAB_ASSETS/fixture/"
cp -a "$SOURCE/portable-arch/build-usb-inner.sh" \
    "$LAB_ASSETS/portable-arch/"
cp -a "$SOURCE/." "$VERIFIER_COPY/"

source_hash=$("$PYTHON_BIN" "$SOURCE/tree_hash.py" "$SOURCE")
environment_hash=$("$PYTHON_BIN" "$SOURCE/tree_hash.py" "$ENVIRONMENT_COPY")
verifier_hash=$("$PYTHON_BIN" "$SOURCE/tree_hash.py" "$VERIFIER_COPY")

printf 'source %s\n' "$source_hash"
printf 'environment-public %s\n' "$environment_hash"
printf 'verifier %s\n' "$verifier_hash"

[[ "$source_hash" == "$verifier_hash" ]]
[[ "$(find "$ENVIRONMENT_COPY" -type f | wc -l)" -eq 6 ]]
cmp "$SOURCE/portable-arch/build-usb.sh" \
    "$ENVIRONMENT_COPY/portable-arch/build-usb.sh"
cmp "$SOURCE/portable-arch/profile_hash.py" \
    "$ENVIRONMENT_COPY/portable-arch/profile_hash.py"
for document in credentials.yaml PROFILE_CONSTRAINTS.md PROTOCOL.md test_conditions.md; do
    cmp "$SOURCE/portable-arch/docs/$document" \
        "$ENVIRONMENT_COPY/portable-arch/docs/$document"
done
cmp "$SOURCE/bumble-requirements.txt" \
    "$LAB_ASSETS/bumble-requirements.txt"
cmp "$SOURCE/docker/vwifi.patch" "$LAB_ASSETS/docker/vwifi.patch"
cmp "$SOURCE/portable-arch/build-usb-inner.sh" \
    "$LAB_ASSETS/portable-arch/build-usb-inner.sh"
diff -qr "$SOURCE/fixture/ap-guest" "$LAB_ASSETS/fixture/ap-guest"
diff -qr "$SOURCE/fixture/guest-fixed" "$LAB_ASSETS/fixture/guest-fixed"
