#!/bin/bash
# Build a public ad-hoc release without reading or changing local signing identities.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
if [ "$#" -lt 1 ] || [ "$#" -gt 2 ] || ! [[ "$1" =~ ^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ]]; then
    echo "Usage: scripts/package-public.sh vMAJOR.MINOR.PATCH [new-output-directory]" >&2
    exit 2
fi
VERSION="$1"
SHORT_VERSION="${VERSION#v}"
OUTPUT="${2:-$ROOT/.build/public-release/$VERSION}"
if [ "$(uname -s)" != "Darwin" ] || [ "$(uname -m)" != "arm64" ]; then
    echo "Public builds require an Apple silicon Mac with Command Line Tools." >&2
    exit 1
fi
if [ -e "$OUTPUT" ] || [ -L "$OUTPUT" ]; then
    echo "Output already exists; choose a new directory: $OUTPUT" >&2
    exit 2
fi
mkdir -p "$(dirname "$OUTPUT")" "$ROOT/.build"
OUTPUT="$(cd "$(dirname "$OUTPUT")" && pwd -P)/$(basename "$OUTPUT")"
WORK="$(mktemp -d "$ROOT/.build/public-package.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/output" "$WORK/tmp" "$WORK/module-cache"
cd "$ROOT"

# Keep this compilation independent of build.sh/sign.sh: those intentionally use
# the developer's pinned local identity, while public packages use ad-hoc signing.
echo "-- Compiling public release $VERSION"
swiftc -O -o "$WORK/miremote" \
    -target arm64-apple-macosx14.0 \
    -file-prefix-map "$ROOT=." \
    -module-cache-path "$WORK/module-cache" \
    -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __info_plist -Xlinker Resources/Info-cli.plist \
    Sources/MiRemote/App/*.swift \
    Sources/MiRemote/Bluetooth/*.swift \
    Sources/MiRemote/Audio/*.swift \
    Sources/MiRemote/Actions/*.swift \
    Sources/MiRemote/HID/*.swift \
    Sources/MiRemote/Mapping/*.swift \
    Sources/MiRemote/Integrations/*.swift \
    Sources/MiRemote/UI/*.swift
codesign --force --identifier com.miremote.cli --sign - --timestamp=none "$WORK/miremote"
if ! "$WORK/miremote" --self-test > "$WORK/self-test.log" 2>&1; then
    cat "$WORK/self-test.log" >&2
    exit 1
fi
echo "-- Built-in self-test passed"

APP="$WORK/output/MiRemote.app"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
sed -e "s/@SHORT_VERSION@/$SHORT_VERSION/g" \
    -e "s/@BUILD_VERSION@/$SHORT_VERSION/g" \
    Resources/Info-app.plist > "$APP/Contents/Info.plist"
plutil -lint "$APP/Contents/Info.plist" > /dev/null
cp -X "$WORK/miremote" "$APP/Contents/MacOS/miremote"
chmod 755 "$APP/Contents/MacOS/miremote"
cp -X Resources/AppIcon.icns "$APP/Contents/Resources/AppIcon.icns"
cp -X LICENSE "$APP/Contents/Resources/LICENSE"
if [ -f NOTICE ]; then
    cp -X NOTICE "$APP/Contents/Resources/NOTICE"
else
    printf '%s\n' \
        'Based on https://github.com/godarrenw/mi_remote_control' \
        'Upstream baseline: c2c92899e6a8ecf9dbd85212a1ee2842b0343ec0' \
        'Public distribution: https://github.com/frankye970227/miremote' \
        > "$APP/Contents/Resources/NOTICE"
fi
codesign --force --identifier com.miremote.controller --sign - --timestamp=none "$APP"
codesign --verify --strict "$APP"
if [ "$(lipo -archs "$APP/Contents/MacOS/miremote")" != "arm64" ]; then
    echo "Unexpected binary architecture." >&2
    exit 1
fi

ZIP="$WORK/output/MiRemote-macos-arm64.zip"
ditto -c -k --keepParent --norsrc --noextattr --noacl "$APP" "$ZIP"
mkdir -p "$WORK/unzip"
ditto -x -k --noextattr --noacl "$ZIP" "$WORK/unzip"
codesign --verify --strict "$WORK/unzip/MiRemote.app"
if ! cmp -s "$APP/Contents/MacOS/miremote" "$WORK/unzip/MiRemote.app/Contents/MacOS/miremote"; then
    echo "ZIP round-trip changed the executable." >&2
    exit 1
fi
(cd "$WORK/output" && shasum -a 256 MiRemote-macos-arm64.zip > SHA256SUMS)
if [ -e "$OUTPUT" ] || [ -L "$OUTPUT" ]; then
    echo "Output appeared during packaging; refusing to replace it." >&2
    exit 2
fi
mv "$WORK/output" "$OUTPUT"
echo "Public release: $OUTPUT/MiRemote-macos-arm64.zip"
echo "Checksums: $OUTPUT/SHA256SUMS"
echo "Ad-hoc signed; not Apple notarized. System permissions require user confirmation."
