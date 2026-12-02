#!/bin/bash
# 同一证书 + 同一标识构成稳定身份，内容哈希可变。
set -euo pipefail
SIGN_TARGET="${1:?需要待签名路径}"
SIGN_ID="${2:?需要程序标识}"
SIGN_KEYCHAIN="$HOME/Library/Keychains/login.keychain-db"
PIN_FILE="$HOME/Library/Application Support/MiRemote/Signing/identity.sha1"
if [ ! -f "$PIN_FILE" ]; then
    if [ "${3:-}" = "--allow-adhoc" ]; then
        codesign --force --identifier "$SIGN_ID" --sign - "$SIGN_TARGET"
        exit 0
    fi
    echo "尚未初始化固定签名，请先运行 scripts/setup-signing.sh。" >&2
    exit 1
fi
SIGN_SHA="$(cat "$PIN_FILE")"
if ! [[ "$SIGN_SHA" =~ ^[[:xdigit:]]{40}$ ]] \
    || ! security find-identity -v -p codesigning "$SIGN_KEYCHAIN" | grep -q "$SIGN_SHA"; then
    echo "固定签名证书不可用，停止构建；不会回退临时签名。请检查登录钥匙串或重跑 setup-signing.sh。" >&2
    exit 1
fi
codesign --force --keychain "$SIGN_KEYCHAIN" --identifier "$SIGN_ID" \
    --sign "$SIGN_SHA" \
    --requirements "=designated => identifier \"$SIGN_ID\" and certificate leaf = H\"$SIGN_SHA\"" \
    "$SIGN_TARGET"
codesign --verify --strict "$SIGN_TARGET"
