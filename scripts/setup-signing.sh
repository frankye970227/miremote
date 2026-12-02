#!/bin/bash
# 本机一次性固定签名。私钥只保存在登录钥匙串，仓库中不保存凭据。
set -euo pipefail
umask 077
CERT_CN="MiRemote Dev"
SIGN_KEYCHAIN="$HOME/Library/Keychains/login.keychain-db"
SIGN_DIR="$HOME/Library/Application Support/MiRemote/Signing"
PIN_FILE="$SIGN_DIR/identity.sha1"
mkdir -p "$SIGN_DIR"
SIGN_TMP="$(mktemp -d)"
trap 'rm -rf "$SIGN_TMP"' EXIT

if security find-certificate -c "$CERT_CN" -p "$SIGN_KEYCHAIN" > "$SIGN_TMP/cert.pem" 2>/dev/null; then
    echo "复用钥匙串中的固定证书，不生成新身份。"
elif [ -f "$PIN_FILE" ]; then
    echo "固定证书已丢失，请恢复原钥匙串；禁止自动换证书导致授权再次失效。" >&2
    exit 1
else
    # 配置文件兼容 macOS LibreSSL 和 OpenSSL 3。
    cat > "$SIGN_TMP/openssl.cnf" <<'EOF'
[req]
distinguished_name = dn
x509_extensions = signing
prompt = no
[dn]
CN = MiRemote Dev
[signing]
basicConstraints = critical,CA:FALSE
keyUsage = critical,digitalSignature
extendedKeyUsage = critical,codeSigning
subjectKeyIdentifier = hash
EOF
    openssl req -x509 -newkey rsa:2048 -sha256 -days 3650 -nodes \
        -config "$SIGN_TMP/openssl.cnf" \
        -keyout "$SIGN_TMP/key.pem" -out "$SIGN_TMP/cert.pem" 2>/dev/null
    openssl rand -hex 32 > "$SIGN_TMP/p12-password"
    openssl pkcs12 -export -name "$CERT_CN" \
        -keypbe PBE-SHA1-3DES -certpbe PBE-SHA1-3DES -macalg sha1 \
        -inkey "$SIGN_TMP/key.pem" -in "$SIGN_TMP/cert.pem" \
        -out "$SIGN_TMP/identity.p12" -passout "file:$SIGN_TMP/p12-password"
    # 仅允许系统 codesign 使用；不使用允许所有应用访问私钥的 -A。
    security import "$SIGN_TMP/identity.p12" -k "$SIGN_KEYCHAIN" \
        -P "$(cat "$SIGN_TMP/p12-password")" -x -T /usr/bin/codesign
fi
CERT_SHA="$(openssl x509 -in "$SIGN_TMP/cert.pem" -noout -fingerprint -sha1 | cut -d= -f2 | tr -d ':')"
if [ -f "$PIN_FILE" ] && [ "$(cat "$PIN_FILE")" != "$CERT_SHA" ]; then
    echo "MiRemote Dev 与已固定的证书不一致，停止；请恢复原证书。" >&2
    exit 1
fi
# 信任步骤被取消后重跑也不能意外创建第二张证书。
printf '%s\n' "$CERT_SHA" > "$PIN_FILE"
cp "$SIGN_TMP/cert.pem" "$SIGN_DIR/certificate.pem"
if ! security find-identity -v -p codesigning "$SIGN_KEYCHAIN" | grep -q "$CERT_SHA"; then
    echo "仅添加当前用户的代码签名信任；macOS 可能要求本机确认。"
    security add-trusted-cert -r trustRoot -p codeSign -k "$SIGN_KEYCHAIN" "$SIGN_DIR/certificate.pem"
fi
if ! security find-identity -v -p codesigning "$SIGN_KEYCHAIN" | grep -q "$CERT_SHA"; then
    echo "证书已保存，信任尚未生效。请在钥匙串访问中仅将该证书的「代码签名」设为「始终信任」。" >&2
    exit 1
fi
echo "固定签名证书已就绪：$CERT_SHA"
echo "运行 scripts/package.sh。首次签名如询问私钥访问，请在系统对话框中允许 codesign。"
