#!/bin/bash
# Install a verified MiRemote release without changing permissions or user settings.
set -euo pipefail

REPOSITORY="frankye970227/miremote"
ASSET="MiRemote-macos-arm64.zip"
BUNDLE_ID="com.miremote.controller"
VERSION=""
DESTINATION=""
NO_OPEN=0
CHECK_ONLY=0
WORK=""
STAGE=""
ROLLBACK_PENDING=0
NEW_INSTALLED=0
KEEP_STAGE=0
COMPLETED=0

say() { printf '%s\n' "$*"; }
die() { printf 'MiRemote: %s\n' "$*" >&2; exit 1; }
usage() {
    cat <<'EOF'
用法：bash scripts/install.sh [选项]
  --version v...         安装指定 Release；默认解析最新稳定版
  --destination /绝对路径/MiRemote.app
                         默认 ~/Applications/MiRemote.app；已有系统安装时复用
  --no-open              安装后不启动 App
  --check                只检查平台、安装位置和正在运行的进程，不下载或安装
  --help                 显示帮助

要求 macOS 14+、Apple Silicon。只从 frankye970227/miremote 的 GitHub
Releases 下载 ZIP 与 SHA256SUMS。不会清除隔离标记、授予权限、修改配置、
钥匙串或 hidutil，也不会强制退出正在运行的 App。
EOF
}

cleanup() {
    local status=$?
    trap - EXIT
    if [ "$status" = 0 ] && [ "$COMPLETED" = 0 ]; then status=1; fi
    if [ "$ROLLBACK_PENDING" = 1 ]; then
        say "安装未完成，正在恢复安装前状态。" >&2
        if [ "$NEW_INSTALLED" = 1 ] && [ -d "$DESTINATION" ]; then
            rm -rf "$DESTINATION" || KEEP_STAGE=1
        fi
        if [ -e "$STAGE/previous.app" ]; then
            if [ ! -e "$DESTINATION" ] && [ ! -L "$DESTINATION" ]; then
                mv "$STAGE/previous.app" "$DESTINATION" || KEEP_STAGE=1
            else
                KEEP_STAGE=1
            fi
        fi
        if [ "$KEEP_STAGE" = 1 ]; then
            say "自动恢复未完成，原 App 备份保留于：$STAGE/previous.app" >&2
            status=1
        fi
    fi
    [ -z "$WORK" ] || rm -rf "$WORK"
    if [ -n "$STAGE" ] && [ "$KEEP_STAGE" = 0 ]; then rm -rf "$STAGE"; fi
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

while [ "$#" -gt 0 ]; do
    case "$1" in
        --help|-h) usage; COMPLETED=1; exit 0 ;;
        --version|--destination)
            [ "$#" -ge 2 ] && [ -n "$2" ] || die "$1 需要参数。"
            if [ "$1" = --version ]; then VERSION="$2"; else DESTINATION="$2"; fi
            shift 2 ;;
        --no-open) NO_OPEN=1; shift ;;
        --check) CHECK_ONLY=1; shift ;;
        *) die "未知参数：$1（请运行 --help）。" ;;
    esac
done

valid_version() { [[ "$1" =~ ^v[0-9][A-Za-z0-9._+-]*$ ]]; }
[ -z "$VERSION" ] || valid_version "$VERSION" || die "版本号必须是 v 开头的安全 Release tag。"
[ "$(uname -s)" = Darwin ] || die "仅支持 macOS。"
[ "$(uname -m)" = arm64 ] || die "当前发行包仅支持 Apple Silicon（arm64），不支持 Intel。"
SYSTEM_VERSION="$(sw_vers -productVersion)"
[[ "$SYSTEM_VERSION" =~ ^[0-9]+(\.[0-9]+){0,2}$ ]] || die "无法识别 macOS 版本。"
[ "${SYSTEM_VERSION%%.*}" -ge 14 ] || die "需要 macOS 14 或更新版本。"
for command in curl plutil shasum unzip zipinfo codesign file pgrep ditto diff mktemp; do
    command -v "$command" >/dev/null 2>&1 || die "缺少系统工具：$command"
done

if [ -z "$DESTINATION" ]; then
    if [ -e /Applications/MiRemote.app ] || [ -L /Applications/MiRemote.app ]; then
        if [ -e "$HOME/Applications/MiRemote.app" ] || [ -L "$HOME/Applications/MiRemote.app" ]; then
            die "系统和用户 Applications 都有 MiRemote，请用 --destination 明确选择已有副本。"
        fi
        [ -w /Applications ] || die "已有 /Applications/MiRemote.app，但目录不可写。请手动管理该副本，或明确指定其他 --destination；不会悄悄创建第二份。"
        DESTINATION="/Applications/MiRemote.app"
        say "检测到系统安装，将更新：$DESTINATION"
    else
        DESTINATION="$HOME/Applications/MiRemote.app"
    fi
fi

# A full .app path, with no path aliases or system-directory targets.
case "$DESTINATION" in
    /*/MiRemote.app) ;;
    *) die "--destination 必须是以 /MiRemote.app 结尾的绝对路径。" ;;
esac
case "$DESTINATION" in
    *//*|*/./*|*/../*|/System/*|/usr/*|/bin/*|/sbin/*|/Library/*)
        die "安装路径含有不安全的路径片段或位于系统目录。" ;;
esac
if LC_ALL=C printf '%s' "$DESTINATION" | LC_ALL=C grep -q '[[:cntrl:]]'; then
    die "安装路径不能包含控制字符。"
fi
PARENT="${DESTINATION%/*}"
[ -n "$PARENT" ] || die "不能安装到文件系统根目录。"
ANCESTOR="$DESTINATION"
while [ "$ANCESTOR" != / ]; do
    [ ! -L "$ANCESTOR" ] || die "安装路径不能经过符号链接：$ANCESTOR"
    ANCESTOR="${ANCESTOR%/*}"
    [ -n "$ANCESTOR" ] || ANCESTOR=/
done
WRITABLE_PARENT="$PARENT"
while [ ! -e "$WRITABLE_PARENT" ]; do
    WRITABLE_PARENT="${WRITABLE_PARENT%/*}"
    [ -n "$WRITABLE_PARENT" ] || WRITABLE_PARENT=/
done
[ -d "$WRITABLE_PARENT" ] && [ -w "$WRITABLE_PARENT" ] || die "安装目录不可写：${PARENT}（不会调用 sudo）。"

plist_value() { plutil -extract "$2" raw -o - "$1" 2>/dev/null; }
check_existing() {
    if [ -e "$DESTINATION" ]; then
        [ -d "$DESTINATION" ] || die "目标已存在但不是 App 目录。"
        [ "$(plist_value "$DESTINATION/Contents/Info.plist" CFBundleIdentifier)" = "$BUNDLE_ID" ] \
            || die "目标 App 身份不匹配，拒绝覆盖。请先人工检查或移走该目录。"
        codesign --verify --strict --deep "$DESTINATION" >/dev/null 2>&1 \
            || die "已有 App 的签名校验失败，拒绝覆盖未知或已修改的副本。"
    fi
}
check_running() {
    if pgrep -x miremote >/dev/null 2>&1 || pgrep -x MiRemote >/dev/null 2>&1; then
        die "MiRemote 正在运行。请从菜单栏正常退出后重试；安装程序不会强制结束它。"
    fi
}
check_existing
check_running
say "平台：macOS $SYSTEM_VERSION / arm64；安装位置：$DESTINATION"
if [ "$CHECK_ONLY" = 1 ]; then
    say "安装前检查通过。本次没有下载、安装或启动 App。"
    COMPLETED=1
    exit 0
fi

WORK="$(mktemp -d "${TMPDIR:-/tmp}/miremote-download.XXXXXX")"
download() {
    curl --fail --location --silent --show-error --proto '=https' --proto-redir '=https' \
        --tlsv1.2 --retry 2 --connect-timeout 15 --max-time 300 --output "$2" "$1"
}
# Resolve once, then keep both downloads on that same release even if a newer
# application is published while this installation is in progress.
RELEASE_ENDPOINT="https://api.github.com/repos/$REPOSITORY/releases/latest"
if [ -n "$VERSION" ]; then
    RELEASE_ENDPOINT="https://api.github.com/repos/$REPOSITORY/releases/tags/$VERSION"
fi
download "$RELEASE_ENDPOINT" "$WORK/release.json"
release_value() { plutil -extract "$1" raw -expect "$2" -o - "$WORK/release.json" 2>/dev/null; }
RESOLVED_VERSION="$(release_value tag_name string)" || die "无法解析 Release 版本号。"
valid_version "$RESOLVED_VERSION" || die "Release 返回了不安全的版本号。"
[ -z "$VERSION" ] || [ "$RESOLVED_VERSION" = "$VERSION" ] || die "Release 版本与指定版本不一致。"
[ "$(release_value draft bool)" = false ] || die "Release 是草稿或缺少有效的发布状态。"
[ "$(release_value prerelease bool)" = false ] || die "Release 是预发布版或缺少有效的稳定状态。"
VERSION="$RESOLVED_VERSION"
ASSET_COUNT="$(release_value assets array)" || die "Release 缺少有效的附件列表。"
[[ "$ASSET_COUNT" =~ ^[0-9]+$ ]] || die "Release 附件列表无法解析。"
APP_MATCHES=0
SUM_MATCHES=0
for ((INDEX=0; INDEX<ASSET_COUNT; INDEX++)); do
    NAME="$(release_value "assets.$INDEX.name" string)" || die "Release 附件名称无效。"
    case "$NAME" in
        "$ASSET"|SHA256SUMS)
            [ "$(release_value "assets.$INDEX.state" string)" = uploaded ] || die "Release 必需附件尚未上传完成：$NAME"
            EXPECTED_URL="https://github.com/$REPOSITORY/releases/download/$VERSION/$NAME"
            [ "$(release_value "assets.$INDEX.browser_download_url" string)" = "$EXPECTED_URL" ] || die "Release 必需附件下载地址不匹配：$NAME"
            if [ "$NAME" = "$ASSET" ]; then APP_MATCHES=$((APP_MATCHES + 1)); else SUM_MATCHES=$((SUM_MATCHES + 1)); fi
            ;;
    esac
done
[ "$APP_MATCHES" = 1 ] && [ "$SUM_MATCHES" = 1 ] || die "Release 必须恰有一个 $ASSET 和一个 SHA256SUMS；不会退回旧版本。"
say "本次安装固定使用正式 Release：$VERSION"
BASE_URL="https://github.com/$REPOSITORY/releases/download/$VERSION"
say "下载 MiRemote ${VERSION}。"
download "$BASE_URL/$ASSET" "$WORK/$ASSET"
download "$BASE_URL/SHA256SUMS" "$WORK/SHA256SUMS"
EXPECTED="$(awk -v asset="$ASSET" '
    ($2 == asset || $2 == "*" asset) {
        if (NF != 2 || length($1) != 64 || $1 ~ /[^0123456789abcdefABCDEF]/) bad=1
        count++; hash=tolower($1)
    }
    END { if (bad || count != 1) exit 1; print hash }
' "$WORK/SHA256SUMS")" || die "SHA256SUMS 中必须恰有一条有效的 $ASSET 校验值。"
ACTUAL="$(shasum -a 256 "$WORK/$ASSET" | awk '{ print $1 }')"
[ "$ACTUAL" = "$EXPECTED" ] || die "下载文件 SHA256 不匹配，安装已停止，原 App 未改动。"

# Inspect every entry before extraction. This package contains only regular files
# and directories; rejecting symlinks also prevents extraction through a link.
unzip -Z -1 "$WORK/$ASSET" > "$WORK/entries" || die "ZIP 目录无法读取。"
[ -s "$WORK/entries" ] || die "ZIP 为空。"
while IFS= read -r entry || [ -n "$entry" ]; do
    case "$entry" in
        MiRemote.app|MiRemote.app/*) ;;
        *) die "ZIP 含有 App 以外的路径，拒绝解压。" ;;
    esac
    case "$entry" in
        *\\*|*//*|*/./*|*/../*|*/..|*/.) die "ZIP 含有不安全路径，拒绝解压。" ;;
    esac
    if LC_ALL=C printf '%s' "$entry" | LC_ALL=C grep -q '[[:cntrl:]]'; then
        die "ZIP 文件名包含控制字符，拒绝解压。"
    fi
done < "$WORK/entries"
zipinfo -l "$WORK/$ASSET" > "$WORK/modes" || die "ZIP 类型信息无法读取。"
ENTRY_COUNT="$(wc -l < "$WORK/entries" | tr -d ' ')"
awk -v expected="$ENTRY_COUNT" '
    length($1) == 10 && $1 ~ /^[bcdlps-]/ {
        count++; if (substr($1,1,1) != "-" && substr($1,1,1) != "d") bad=1
    }
    END { if (bad || count != expected) exit 1 }
' "$WORK/modes" || die "ZIP 含有符号链接、特殊文件或无法识别的文件类型。"
mkdir "$WORK/unpacked"
unzip -q "$WORK/$ASSET" -d "$WORK/unpacked" || die "ZIP 解压失败。"

validate_app() {
    local app="$1" minimum executable
    [ -d "$app" ] && [ ! -L "$app" ] || return 1
    [ "$(plist_value "$app/Contents/Info.plist" CFBundleIdentifier)" = "$BUNDLE_ID" ] || return 1
    [ "$(plist_value "$app/Contents/Info.plist" CFBundleShortVersionString)" = "${VERSION#v}" ] || return 1
    executable="$(plist_value "$app/Contents/Info.plist" CFBundleExecutable)" || return 1
    [ "$executable" = miremote ] && [ -x "$app/Contents/MacOS/miremote" ] || return 1
    minimum="$(plist_value "$app/Contents/Info.plist" LSMinimumSystemVersion)" || return 1
    [[ "$minimum" =~ ^[0-9]+(\.[0-9]+){0,2}$ ]] || return 1
    [ "${minimum%%.*}" -ge 14 ] || return 1
    awk -v have="$SYSTEM_VERSION" -v need="$minimum" 'BEGIN {
        split(have,h,"."); split(need,n,".")
        for(i=1;i<=3;i++) { if(h[i]+0>n[i]+0) exit 0; if(h[i]+0<n[i]+0) exit 1 }
    }' || return 1
    # /usr/bin/lipo is a developer-tools shim on a clean Mac. The system file
    # utility reads the Mach-O header without requiring Xcode or CLT. Only the
    # exact thin arm64 executable format promised by this release is accepted.
    [ "$(LC_ALL=C file -b "$app/Contents/MacOS/miremote")" = 'Mach-O 64-bit executable arm64' ] || return 1
    codesign --verify --strict --deep "$app" >/dev/null 2>&1 || return 1
}
SOURCE="$WORK/unpacked/MiRemote.app"
validate_app "$SOURCE" || die "App 的签名、身份、可执行文件架构或最低系统版本校验失败。"
check_running
check_existing
if [ -d "$DESTINATION" ] && diff -qr "$SOURCE" "$DESTINATION" >/dev/null 2>&1; then
    say "相同版本的 App 已安装，无需替换。"
else
    mkdir -p "$PARENT"
    STAGE="$(mktemp -d "$PARENT/.miremote-install.XXXXXX")"
    ditto "$SOURCE" "$STAGE/new.app"
    validate_app "$STAGE/new.app" || die "暂存 App 校验失败，原 App 未改动。"
    # Check again immediately before replacing an existing installation.
    check_running
    check_existing
    ROLLBACK_PENDING=1
    if [ -e "$DESTINATION" ]; then mv "$DESTINATION" "$STAGE/previous.app"; fi
    mv "$STAGE/new.app" "$DESTINATION"
    NEW_INSTALLED=1
    validate_app "$DESTINATION" || die "安装后验证失败。"
    ROLLBACK_PENDING=0
    say "已安装 MiRemote ${VERSION}：$DESTINATION"
fi
say "首次使用请按 macOS 提示确认打开，并在系统设置中授予输入监控、辅助功能和所需蓝牙权限。"
say "如被 Gatekeeper 拦截，请在系统设置 → 隐私与安全性核对来源后选择打开。"
say "遥控器配对、BlackHole 和语音工具设置仍需按 App 向导完成；配置和钥匙串保持原样。"
if [ "$NO_OPEN" = 0 ]; then
    open "$DESTINATION" || say "App 已安装；系统暂未允许启动，请按上述指引手动打开。" >&2
fi
COMPLETED=1
