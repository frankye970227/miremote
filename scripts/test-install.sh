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
    local version="${4:-0.2.0}"
    local directory="$TEST_ROOT/fixture-$name"
    mkdir -p "$directory/MiRemote.app/Contents/MacOS" "$directory/MiRemote.app/Contents/Resources"
    cat > "$directory/MiRemote.app/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>$identifier</string>
<key>CFBundleShortVersionString</key><string>$version</string>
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
make_fixture future com.miremote.controller 14.0 0.3.0
mkdir -p "$TEST_ROOT/symlink/MiRemote.app"
ln -s /etc "$TEST_ROOT/symlink/MiRemote.app/link"
(cd "$TEST_ROOT/symlink" && /usr/bin/zip -qry "$TEST_ROOT/symlink.zip" MiRemote.app)
shasum -a 256 "$TEST_ROOT/symlink.zip" | awk '{ print $1 "  MiRemote-macos-arm64.zip" }' > "$TEST_ROOT/symlink.sums"
printf '%064d  MiRemote-macos-arm64.zip\n' 0 > "$TEST_ROOT/bad.sums"
make_release() {
    local output="$1" tag="$2"
    cat > "$output" <<EOF
{"tag_name":"$tag","draft":false,"prerelease":false,"assets":[
  {"name":"MiRemote-macos-arm64.zip","state":"uploaded","browser_download_url":"https://github.com/frankye970227/miremote/releases/download/$tag/MiRemote-macos-arm64.zip"},
  {"name":"SHA256SUMS","state":"uploaded","browser_download_url":"https://github.com/frankye970227/miremote/releases/download/$tag/SHA256SUMS"}
]}
EOF
}
make_release "$TEST_ROOT/stable.json" v0.2.0
make_release "$TEST_ROOT/future.json" v0.3.0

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
    */releases/latest)
        [ "${MOCK_METADATA_FAILURE:-0}" != 1 ] || exit 22
        cp "$MOCK_LATEST_MANIFEST" "$output" ;;
    */releases/tags/*)
        [ "${MOCK_METADATA_FAILURE:-0}" != 1 ] || exit 22
        cp "$MOCK_TAG_MANIFEST" "$output" ;;
    */MiRemote-macos-arm64.zip)
        [ "${MOCK_APP_DOWNLOAD_FAILURE:-0}" != 1 ] || exit 22
        cp "$FIXTURE_ARCHIVE" "$output" ;;
    */SHA256SUMS)
        [ "${MOCK_SUM_DOWNLOAD_FAILURE:-0}" != 1 ] || exit 22
        cp "$FIXTURE_SUMS" "$output" ;;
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
        MOCK_ARCH MOCK_TRAVERSAL MOCK_BAD_SIGNATURE MOCK_METADATA_FAILURE \
        MOCK_APP_DOWNLOAD_FAILURE MOCK_SUM_DOWNLOAD_FAILURE || true
    export FIXTURE_ARCHIVE="$TEST_ROOT/new.zip" FIXTURE_SUMS="$TEST_ROOT/new.sums"
    export MOCK_LATEST_MANIFEST="$CASE_DIR/latest.json" MOCK_TAG_MANIFEST="$CASE_DIR/tagged.json"
    cp "$TEST_ROOT/stable.json" "$MOCK_LATEST_MANIFEST"
    cp "$TEST_ROOT/stable.json" "$MOCK_TAG_MANIFEST"
    : > "$TEST_ROOT/curl.log"
}
seed_old() { /usr/bin/ditto "$TEST_ROOT/fixture-old/MiRemote.app" "$DESTINATION"; }
assert_old() { [ "$(cat "$DESTINATION/Contents/Resources/version")" = old ]; }
assert_new() { [ "$(cat "$DESTINATION/Contents/Resources/version")" = new ]; }
run_install() { bash "$ROOT/scripts/install.sh" --version v0.2.0 --destination "$DESTINATION" --no-open "$@" > "$CASE_DIR/output" 2>&1; }
run_latest() { bash "$ROOT/scripts/install.sh" --destination "$DESTINATION" --no-open "$@" > "$CASE_DIR/output" 2>&1; }
expect_failure() {
    if run_install "$@"; then cat "$CASE_DIR/output"; echo 'FAIL: expected refusal' >&2; exit 1; fi
}
expect_latest_failure() {
    if run_latest; then cat "$CASE_DIR/output"; echo 'FAIL: expected latest refusal' >&2; exit 1; fi
}
assert_metadata_only() {
    [ "$(wc -l < "$TEST_ROOT/curl.log" | tr -d ' ')" = 1 ]
    ! grep -q '/releases/download/' "$TEST_ROOT/curl.log"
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
make_release "$MOCK_TAG_MANIFEST" v0.3.0
expect_failure --version v0.3.0
assert_old
grep -q '/releases/download/v0.3.0/MiRemote-macos-arm64.zip$' "$TEST_ROOT/curl.log"
grep -q 'App 的签名、身份、可执行文件架构或最低系统版本校验失败' "$CASE_DIR/output"
pass 'App version must match the requested Release tag'

new_case
rm -f "$TEST_ROOT/curl.log"
run_install --check
[ ! -e "$TEST_ROOT/curl.log" ] && [ ! -e "$DESTINATION" ]
pass 'check mode performs no download or installation'

new_case
seed_old
cp "$TEST_ROOT/future.json" "$MOCK_LATEST_MANIFEST"
export FIXTURE_ARCHIVE="$TEST_ROOT/future.zip" FIXTURE_SUMS="$TEST_ROOT/future.sums"
run_latest
[ "$(cat "$DESTINATION/Contents/Resources/version")" = future ]
[ "$(plutil -extract CFBundleShortVersionString raw -o - "$DESTINATION/Contents/Info.plist")" = 0.3.0 ]
[ "$(grep -c '/releases/latest$' "$TEST_ROOT/curl.log")" = 1 ]
[ "$(grep -c '/releases/download/v0.3.0/MiRemote-macos-arm64.zip$' "$TEST_ROOT/curl.log")" = 1 ]
[ "$(grep -c '/releases/download/v0.3.0/SHA256SUMS$' "$TEST_ROOT/curl.log")" = 1 ]
[ "$(wc -l < "$TEST_ROOT/curl.log" | tr -d ' ')" = 3 ]
! grep -q '/releases/download/v0.2.0/' "$TEST_ROOT/curl.log"
pass 'unchanged installer resolves latest once and installs a future App from one exact tag'

new_case
cp "$TEST_ROOT/future.json" "$MOCK_LATEST_MANIFEST"
run_install
assert_new
! grep -q '/releases/latest$' "$TEST_ROOT/curl.log"
[ "$(grep -c '/releases/tags/v0.2.0$' "$TEST_ROOT/curl.log")" = 1 ]
[ "$(grep -c '/releases/download/v0.2.0/' "$TEST_ROOT/curl.log")" = 2 ]
[ "$(wc -l < "$TEST_ROOT/curl.log" | tr -d ' ')" = 3 ]
pass 'explicit stable version skips latest and downloads only the requested tag'

new_case
seed_old
cp "$TEST_ROOT/future.json" "$MOCK_TAG_MANIFEST"
expect_failure
assert_old
assert_metadata_only
grep -q '/releases/tags/v0.2.0$' "$TEST_ROOT/curl.log"
pass 'explicit version rejects mismatched metadata without falling back'

new_case
seed_old
plutil -replace prerelease -bool true "$MOCK_TAG_MANIFEST"
expect_failure
assert_old
assert_metadata_only
! grep -q '/releases/latest$' "$TEST_ROOT/curl.log"
pass 'explicit version also refuses prereleases'

for invalid_release in api-failure invalid-json missing-tag tag-type unsafe-tag \
    missing-draft draft-type draft missing-prerelease prerelease-type prerelease \
    missing-assets assets-type missing-app missing-sums duplicate-app duplicate-sums \
    app-not-uploaded sums-not-uploaded app-wrong-url sums-wrong-url asset-name-type; do
    new_case
    seed_old
    cp "$TEST_ROOT/future.json" "$MOCK_LATEST_MANIFEST"
    case "$invalid_release" in
        api-failure) export MOCK_METADATA_FAILURE=1 ;;
        invalid-json) printf '{broken JSON\n' > "$MOCK_LATEST_MANIFEST" ;;
        missing-tag) plutil -remove tag_name "$MOCK_LATEST_MANIFEST" ;;
        tag-type) plutil -replace tag_name -integer 300 "$MOCK_LATEST_MANIFEST" ;;
        unsafe-tag) plutil -replace tag_name -string 'v0.3.0/../v0.2.0' "$MOCK_LATEST_MANIFEST" ;;
        missing-draft) plutil -remove draft "$MOCK_LATEST_MANIFEST" ;;
        draft-type) plutil -replace draft -string false "$MOCK_LATEST_MANIFEST" ;;
        draft) plutil -replace draft -bool true "$MOCK_LATEST_MANIFEST" ;;
        missing-prerelease) plutil -remove prerelease "$MOCK_LATEST_MANIFEST" ;;
        prerelease-type) plutil -replace prerelease -string false "$MOCK_LATEST_MANIFEST" ;;
        prerelease) plutil -replace prerelease -bool true "$MOCK_LATEST_MANIFEST" ;;
        missing-assets) plutil -remove assets "$MOCK_LATEST_MANIFEST" ;;
        assets-type) plutil -replace assets -string invalid "$MOCK_LATEST_MANIFEST" ;;
        missing-app) plutil -remove assets.0 "$MOCK_LATEST_MANIFEST" ;;
        missing-sums) plutil -remove assets.1 "$MOCK_LATEST_MANIFEST" ;;
        duplicate-app) plutil -insert assets.2 -json '{"name":"MiRemote-macos-arm64.zip","state":"uploaded","browser_download_url":"https://github.com/frankye970227/miremote/releases/download/v0.3.0/MiRemote-macos-arm64.zip"}' "$MOCK_LATEST_MANIFEST" ;;
        duplicate-sums) plutil -insert assets.2 -json '{"name":"SHA256SUMS","state":"uploaded","browser_download_url":"https://github.com/frankye970227/miremote/releases/download/v0.3.0/SHA256SUMS"}' "$MOCK_LATEST_MANIFEST" ;;
        app-not-uploaded) plutil -replace assets.0.state -string starter "$MOCK_LATEST_MANIFEST" ;;
        sums-not-uploaded) plutil -replace assets.1.state -string starter "$MOCK_LATEST_MANIFEST" ;;
        app-wrong-url) plutil -replace assets.0.browser_download_url -string 'https://github.com/frankye970227/miremote/releases/download/v0.2.0/MiRemote-macos-arm64.zip' "$MOCK_LATEST_MANIFEST" ;;
        sums-wrong-url) plutil -replace assets.1.browser_download_url -string 'https://example.invalid/SHA256SUMS' "$MOCK_LATEST_MANIFEST" ;;
        asset-name-type) plutil -replace assets.0.name -integer 1 "$MOCK_LATEST_MANIFEST" ;;
    esac
    expect_latest_failure
    assert_old
    assert_metadata_only
    [ "$(grep -c '/releases/latest$' "$TEST_ROOT/curl.log")" = 1 ]
    pass "latest rejects $invalid_release before any App download; no old-version fallback"
done

for failed_download in app sums; do
    new_case
    seed_old
    cp "$TEST_ROOT/future.json" "$MOCK_LATEST_MANIFEST"
    export FIXTURE_ARCHIVE="$TEST_ROOT/future.zip" FIXTURE_SUMS="$TEST_ROOT/future.sums"
    if [ "$failed_download" = app ]; then export MOCK_APP_DOWNLOAD_FAILURE=1
    else export MOCK_SUM_DOWNLOAD_FAILURE=1; fi
    expect_latest_failure
    assert_old
    [ "$(grep -c '/releases/latest$' "$TEST_ROOT/curl.log")" = 1 ]
    ! grep -q '/releases/download/v0.2.0/' "$TEST_ROOT/curl.log"
    pass "failed $failed_download download preserves old App without fallback"
done

[ ! -e "$TEST_ROOT/lipo.called" ]
pass 'installer requires no lipo developer-tools invocation'

printf 'All installer isolation tests passed. No real App, configuration or keychain was changed.\n'
