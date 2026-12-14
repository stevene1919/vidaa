#!/bin/sh
# -----------------------------------------------------------------------------
# VIDAA Smart TV Integration — Zero-Setup Diagnostics Runner
#
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/stevene1919/vidaa/main/scripts/diag.sh | sh -s -- --ip <TV_IP>
#
# Examples:
#   curl -fsSL https://raw.githubusercontent.com/stevene1919/vidaa/main/scripts/diag.sh | sh -s -- --ip 192.168.1.50
#   curl -fsSL https://raw.githubusercontent.com/stevene1919/vidaa/main/scripts/diag.sh | sh -s -- --ip 192.168.1.50 --probe
# -----------------------------------------------------------------------------
set -eu

TMP_DIR=$(mktemp -d /tmp/vidaa-diag-XXXXXX 2>/dev/null || mktemp -d -t 'vidaa-diag')
cleanup() {
    rm -rf "$TMP_DIR"
}
trap cleanup EXIT INT TERM

# Check python3
if ! command -v python3 >/dev/null 2>&1; then
    echo "ERROR: python3 is required but not installed." >&2
    exit 1
fi

# Download archive from GitHub
TAR_URL="https://codeload.github.com/stevene1919/vidaa/tar.gz/refs/heads/main"

echo "==> 📦 Fetching diagnostic tools from stevene1919/vidaa..."
if command -v curl >/dev/null 2>&1; then
    curl -fsSL "$TAR_URL" | tar -xz -C "$TMP_DIR" --strip-components=1
elif command -v wget >/dev/null 2>&1; then
    wget -qO- "$TAR_URL" | tar -xz -C "$TMP_DIR" --strip-components=1
else
    echo "ERROR: Neither curl nor wget is available." >&2
    exit 1
fi

cd "$TMP_DIR"

ACTION="report"
case "${1:-}" in
    report|probe|ping|test-ssl|upnp|sniff|probe-udp|listen|state|dump-state)
        ACTION="$1"
        shift
        ;;
esac

echo "==> 🔬 Running TV diagnostics ($ACTION)..."
if python3 -c "import aiomqtt, cryptography, defusedxml, aiohttp" >/dev/null 2>&1; then
    python3 scripts/test_client.py "$ACTION" "$@"
elif command -v uv >/dev/null 2>&1; then
    echo "==> ⚡ Running in isolated uv environment (aiomqtt, cryptography, defusedxml, aiohttp)..."
    uv run --no-project --with aiomqtt --with cryptography --with defusedxml --with aiohttp python scripts/test_client.py "$ACTION" "$@"
else
    echo "==> ⚡ Creating isolated temporary venv (aiomqtt, cryptography, defusedxml, aiohttp)..."
    if ! python3 -m venv "$TMP_DIR/.venv" >/dev/null 2>&1; then
        echo "ERROR: Could not create a temporary virtual environment (install python3-venv or uv)." >&2
        exit 1
    fi
    "$TMP_DIR/.venv/bin/pip" install --quiet --disable-pip-version-check aiomqtt cryptography defusedxml aiohttp
    "$TMP_DIR/.venv/bin/python" scripts/test_client.py "$ACTION" "$@"
fi
