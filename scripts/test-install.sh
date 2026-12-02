#!/bin/bash
# Isolated installer tests. All Apps, downloads and mocked tools live in a temp directory.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
TEST_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/miremote-installer-test.XXXXXX")"
TEST_ROOT="$(cd "$TEST_ROOT" && pwd -P)"
finish() {
    local result=$?
    if [ "$result" -ne 0 ] && [ -n "${CASE_DIR:-}" ] && [ -f "$CASE_DIR/output" ]; then
        cat "$CASE_DIR/output" >&2
    fi
    rm -rf "$TEST_ROOT"
    exit "$result"
}
trap finish EXIT
MOCK_BIN="$TEST_ROOT/bin"
mkdir -p "$MOCK_BIN"

make_fixture() {
    local name="$1" identifier="${2:-com.miremote.controller}" minimum="${3:-14.0}"
    local directory="$TEST_ROOT/fixture-$name"
    mkdir -p "$directory/MiRemote.app/Contents/MacOS" "$directory/MiRemote.app/Contents/Resources"
    cat > "$directory/MiRemote.app/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>$identifier</string>
<key>CFBundleShortVersionString</key><string>0.2.0</string>
<key>CFBundleExecutable</key><string>miremote</string>
<key>LSMinimumSystemVersion</key><string>$minimum</string>
</dict></plist>
EOF
    printf '#!/bin/bash\nexit 0\n' > "$directory/MiRemote.app/Contents/MacOS/miremote"
    chmod +x "$directory/MiRemote.app/Contents/MacOS/miremote"
    printf '%s\n' "$name" > "$directory/MiRemote.app/Contents/Resources/version"
    (cd "$directory" && /usr/bin/zip -qry "$TEST_ROOT/$name.zip" MiRemote.app)
    shasum -a 256 "$TEST_ROOT/$name.zip" | awk '{ print $1 "  MiRemote-macos-arm64.zip" }' > "$TEST_ROOT/$name.sums"
}
make_fixture old
make_fixture new
make_fixture wrong-id org.example.other
make_fixture newer-os com.miremote.controller 99.0
mkdir -p "$TEST_ROOT/symlink/MiRemote.app"
ln -s /etc "$TEST_ROOT/symlink/MiRemote.app/link"
(cd "$TEST_ROOT/symlink" && /usr/bin/zip -qry "$TEST_ROOT/symlink.zip" MiRemote.app)
shasum -a 256 "$TEST_ROOT/symlink.zip" | awk '{ print $1 "  MiRemote-macos-arm64.zip" }' > "$TEST_ROOT/symlink.sums"
printf '%064d  MiRemote-macos-arm64.zip\n' 0 > "$TEST_ROOT/bad.sums"
printf '{"tag_name":"v0.2.0"}\n' > "$TEST_ROOT/release.json"

cat > "$MOCK_BIN/curl" <<'EOF'
#!/bin/bash
set -eu
output=""; url=""
while [ "$#" -gt 0 ]; do
    case "$1" in
        --output) output="$2"; shift 2 ;;
        https://*) url="$1"; shift ;;
        *) shift ;;
    esac
done
printf '%s\n' "$url" >> "$TEST_ROOT/curl.log"
case "$url" in
    */releases/latest) cp "$TEST_ROOT/release.json" "$output" ;;
    */MiRemote-macos-arm64.zip) cp "$FIXTURE_ARCHIVE" "$output" ;;
    */SHA256SUMS) cp "$FIXTURE_SUMS" "$output" ;;
    *) exit 22 ;;
esac
EOF
cat > "$MOCK_BIN/uname" <<'EOF'
#!/bin/bash
case "$1" in -s) echo "${MOCK_SYSTEM:-Darwin}" ;; -m) echo "${MOCK_MACHINE:-arm64}" ;; *) exit 1 ;; esac
EOF
cat > "$MOCK_BIN/sw_vers" <<'EOF'
#!/bin/bash
echo "${MOCK_OS_VERSION:-26.0}"
EOF
cat > "$MOCK_BIN/pgrep" <<'EOF'
#!/bin/bash
[ "${MOCK_RUNNING:-0}" = 1 ]
EOF
cat > "$MOCK_BIN/codesign" <<'EOF'
#!/bin/bash
for app in "$@"; do :; done
if [ "${MOCK_FAIL_INSTALLED:-0}" = 1 ] && [ "$app" = "$EXPECTED_DESTINATION" ] \
    && [ "$(cat "$app/Contents/Resources/version")" = new ]; then exit 1; fi
[ "${MOCK_BAD_SIGNATURE:-0}" != 1 ]
EOF
cat > "$MOCK_BIN/lipo" <<'EOF'
#!/bin/bash
echo 'unexpected developer-tools invocation' > "$TEST_ROOT/lipo.called"
exit 127
EOF
cat > "$MOCK_BIN/file" <<'EOF'
#!/bin/bash
case "${MOCK_ARCH:-arm64}" in
    text) echo 'POSIX shell script text executable' ;;
    universal) echo 'Mach-O universal binary with 2 architectures: [x86_64:Mach-O 64-bit executable x86_64] [arm64:Mach-O 64-bit executable arm64]' ;;
    *) echo "Mach-O 64-bit executable ${MOCK_ARCH:-arm64}" ;;
esac
EOF
cat > "$MOCK_BIN/open" <<'EOF'
#!/bin/bash
printf '%s\n' "$*" >> "$TEST_ROOT/open.log"
EOF
cat > "$MOCK_BIN/unzip" <<'EOF'
#!/bin/bash
if [ "${MOCK_TRAVERSAL:-0}" = 1 ] && [ "${1:-}" = -Z ]; then
    printf 'MiRemote.app/../outside\n'
else
    /usr/bin/unzip "$@"
fi
EOF
chmod +x "$MOCK_BIN"/*

export TEST_ROOT
export PATH="$MOCK_BIN:$PATH"
export FIXTURE_ARCHIVE="$TEST_ROOT/new.zip"
export FIXTURE_SUMS="$TEST_ROOT/new.sums"
CASE_NUMBER=0
new_case() {
    CASE_NUMBER=$((CASE_NUMBER + 1))
    CASE_DIR="$TEST_ROOT/case-$CASE_NUMBER"
    mkdir -p "$CASE_DIR"
    DESTINATION="$CASE_DIR/MiRemote.app"
    export EXPECTED_DESTINATION="$DESTINATION"
    unset MOCK_SYSTEM MOCK_MACHINE MOCK_OS_VERSION MOCK_RUNNING MOCK_FAIL_INSTALLED \
        MOCK_ARCH MOCK_TRAVERSAL MOCK_BAD_SIGNATURE || true
    export FIXTURE_ARCHIVE="$TEST_ROOT/new.zip" FIXTURE_SUMS="$TEST_ROOT/new.sums"
}
seed_old() { /usr/bin/ditto "$TEST_ROOT/fixture-old/MiRemote.app" "$DESTINATION"; }
assert_old() { [ "$(cat "$DESTINATION/Contents/Resources/version")" = old ]; }
assert_new() { [ "$(cat "$DESTINATION/Contents/Resources/version")" = new ]; }
run_install() { bash "$ROOT/scripts/install.sh" --version v0.2.0 --destination "$DESTINATION" --no-open "$@" > "$CASE_DIR/output" 2>&1; }
expect_failure() {
    if run_install "$@"; then cat "$CASE_DIR/output"; echo 'FAIL: expected refusal' >&2; exit 1; fi
}
pass() { printf 'PASS  %s\n' "$1"; }

new_case
run_install
assert_new
run_install
grep -q '无需替换' "$CASE_DIR/output"
[ -z "$(find "$CASE_DIR" -maxdepth 1 -name '.miremote-install.*' -print)" ]
pass 'fresh install and repeat are safe; staging directories cleaned'

new_case
seed_old
run_install
assert_new
pass 'valid upgrade replaces the intended App'

new_case
seed_old
export FIXTURE_SUMS="$TEST_ROOT/bad.sums"
expect_failure
assert_old
grep -q SHA256 "$CASE_DIR/output"
pass 'checksum mismatch preserves the old App'

new_case
seed_old
export MOCK_FAIL_INSTALLED=1
expect_failure
assert_old
grep -q '恢复安装前状态' "$CASE_DIR/output"
pass 'failed installed verification rolls an upgrade back'

new_case
export MOCK_FAIL_INSTALLED=1
expect_failure
[ ! -e "$DESTINATION" ]
pass 'failed fresh install removes the incomplete App'

new_case
seed_old
export MOCK_TRAVERSAL=1
expect_failure
assert_old
grep -q '不安全路径' "$CASE_DIR/output"
pass 'ZIP traversal is rejected before extraction'

new_case
seed_old
export FIXTURE_ARCHIVE="$TEST_ROOT/symlink.zip" FIXTURE_SUMS="$TEST_ROOT/symlink.sums"
expect_failure
assert_old
grep -q '符号链接' "$CASE_DIR/output"
pass 'ZIP symlinks are rejected before extraction'

for platform in linux intel old-os; do
    new_case
    case "$platform" in
        linux) export MOCK_SYSTEM=Linux ;;
        intel) export MOCK_MACHINE=x86_64 ;;
        old-os) export MOCK_OS_VERSION=13.7 ;;
    esac
    expect_failure
    [ ! -e "$DESTINATION" ]
done
pass 'Linux, Intel and pre-macOS-14 platforms are rejected'

new_case
DESTINATION="relative/MiRemote.app"
expect_failure
new_case
DESTINATION="$CASE_DIR/../MiRemote.app"
expect_failure
new_case
mkdir "$CASE_DIR/real"
ln -s "$CASE_DIR/real" "$CASE_DIR/link"
DESTINATION="$CASE_DIR/link/MiRemote.app"
expect_failure
pass 'relative, dot-dot and symlink destinations are rejected'

new_case
seed_old
export MOCK_RUNNING=1
expect_failure
assert_old
grep -q '正常退出' "$CASE_DIR/output"
pass 'running App is refused without killing or overwriting it'

new_case
/usr/bin/ditto "$TEST_ROOT/fixture-wrong-id/MiRemote.app" "$DESTINATION"
expect_failure
[ "$(plutil -extract CFBundleIdentifier raw -o - "$DESTINATION/Contents/Info.plist")" = org.example.other ]
pass 'an existing App with unknown identity is preserved'

for invalid in wrong-id newer-os bad-arch non-mach-o universal arm64e bad-signature; do
    new_case
    seed_old
    case "$invalid" in
        wrong-id|newer-os) export FIXTURE_ARCHIVE="$TEST_ROOT/$invalid.zip" FIXTURE_SUMS="$TEST_ROOT/$invalid.sums" ;;
        bad-arch) export MOCK_ARCH=x86_64 ;;
        non-mach-o) export MOCK_ARCH=text ;;
        universal) export MOCK_ARCH=universal ;;
        arm64e) export MOCK_ARCH=arm64e ;;
        bad-signature) export MOCK_BAD_SIGNATURE=1 ;;
    esac
    expect_failure
    assert_old
done
pass 'invalid bundle, minimum OS, x86, text, universal, arm64e and invalid signatures preserve old App'

new_case
seed_old
expect_failure --version v0.3.0
assert_old
pass 'App version must match the requested Release tag'

new_case
rm -f "$TEST_ROOT/curl.log"
run_install --check
[ ! -e "$TEST_ROOT/curl.log" ] && [ ! -e "$DESTINATION" ]
pass 'check mode performs no download or installation'

new_case
rm -f "$TEST_ROOT/curl.log"
bash "$ROOT/scripts/install.sh" --destination "$DESTINATION" --no-open > "$CASE_DIR/output" 2>&1
assert_new
grep -q '/releases/latest$' "$TEST_ROOT/curl.log"
grep -q '/releases/download/v0.2.0/MiRemote-macos-arm64.zip$' "$TEST_ROOT/curl.log"
pass 'latest API is resolved once, then assets use the exact tag'

[ ! -e "$TEST_ROOT/lipo.called" ]
pass 'installer requires no lipo developer-tools invocation'

printf 'All installer isolation tests passed. No real App, configuration or keychain was changed.\n'
