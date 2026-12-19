#!/bin/bash
# macOS / Bash 3.2. Optional temporary CLIs. No daemon or profile edits.
set -eu
umask 077
if [ "$(uname -s)" != Darwin ]; then
    echo "Run this launcher on macOS."
    exit 1
fi
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
export GH_HOST=github.com GH_PROMPT_DISABLED=1 GIT_TERMINAL_PROMPT=0
unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR GIT_INDEX_FILE GIT_OBJECT_DIRECTORY
folder=$(cd "$(dirname "$0")" && pwd -P)
case "${1:-}" in
    --t10-setup) report=/dev/null ;;
    --t9|--t9-check|--t9-network)
        report=$(mktemp "$folder/mem-result-XXXXXX" 2>/dev/null || mktemp "$HOME/mem-result-XXXXXX") ;;
    *) echo "Start with macOS/Setup.command or a diagnostic launcher."; exit 2 ;;
esac
tmp=$(mktemp -d "${TMPDIR:-/tmp}/mem-run.XXXXXXXX")
trap 'cd /; rm -rf -- "$tmp"' EXIT
cd "$tmp"
note() { printf '%s\n' "$*" | tee -a "$report"; }
if [ "$report" != /dev/null ]; then echo "Report saved to $report"; fi
note "Local check $(date -u +%FT%TZ)"
# Explicit, per-tool consent. Only pinned, hash-checked release assets may run.
confirm_action() {
    local response
    while true; do
        printf '%s [y/n] ' "$1"
        if ! IFS= read -r response; then
            note "No input received. Run this in Terminal."
            return 1
        fi
        case "$response" in
            y|Y|yes|YES) return 0 ;;
            n|N|no|NO) return 1 ;;
            *) printf '%s\n' "Enter y or n." ;;
        esac
    done
}

fetch_cli() {
    local tool=$1 asset expected url label actual file
    case "$tool/$arch" in
        uv/arm64)
            asset=uv-aarch64-apple-darwin.tar.gz
            expected=5aeca67f2283f75235de40d0bd9c0a5bbc5fce23b6d48b3bf9fa1b2db08382ca ;;
        uv/x86_64)
            asset=uv-x86_64-apple-darwin.tar.gz
            expected=617a3211261b0fc739562f0071aa34e9739797c510208ede8e2977c30903d041 ;;
        gh/arm64)
            asset=gh_2.108.0_macOS_arm64.zip
            expected=1d64e18a3b08c9c22109179b4c7e71efee59851afdcf36a67f0dbedbb77dc509 ;;
        gh/x86_64)
            asset=gh_2.108.0_macOS_amd64.zip
            expected=6cbee34b495083414c5d24539741b1cd0628ac96f8ee1007ca205f1a4a3f50c4 ;;
        codex/arm64)
            asset=codex-aarch64-apple-darwin.tar.gz
            expected=a28d9ea62b56fd3a14769f045f433020f654ebc72255cb998d82b59ae0bcbbf7 ;;
        codex/x86_64)
            asset=codex-x86_64-apple-darwin.tar.gz
            expected=da66febe75ecab86284f1207544d395cd04a64f91e7dce96b147630eebe8ac49 ;;
        *) note "No $tool download for this processor."; return 1 ;;
    esac
    if [ "$tool" = gh ]; then
        url="https://github.com/cli/cli/releases/download/v2.108.0/$asset"
        label="GitHub CLI 2.108.0 (about 16 MB)"
    elif [ "$tool" = uv ]; then
        url="https://github.com/astral-sh/uv/releases/download/0.13.9/$asset"
        label="Astral uv 0.13.9"
    else
        url="https://github.com/openai/codex/releases/download/rust-v0.178.0/$asset"
        label="OpenAI Codex CLI 0.178.0 (about 128 MB)"
    fi
    if ! confirm_action "Download, verify and run ${label} from GitHub Releases? Setup keeps required tools."; then
        note "Skipping the $tool download."
        return 1
    fi
    file="$tmp/$asset"
    note "Downloading $tool for ${arch}..."
    if ! curl -q --fail --location --show-error --progress-bar --proto '=https' --proto-redir '=https' \
        --connect-timeout 15 --retry 2 --max-time 300 "$url" -o "$file"; then
        note "Could not download $tool. Check network access and device policies."
        return 1
    fi
    actual=$(shasum -a 256 "$file" 2>/dev/null) || actual=""
    if [ "${actual%% *}" != "$expected" ]; then
        note "SHA-256 mismatch for $tool. Execution blocked."
        return 1
    fi
    if [ "$tool" = gh ]; then
        unzip -p "$file" "${asset%.zip}/bin/gh" > "$tmp/bin/gh" || return 1
    elif [ "$tool" = uv ]; then
        tar -xOzf "$file" "${asset%.tar.gz}/uv" > "$tmp/bin/uv" || return 1
    else
        tar -xOzf "$file" "${asset%.tar.gz}" > "$tmp/bin/codex" || return 1
    fi
    chmod 700 "$tmp/bin/$tool" || return 1
    note "Verified $tool."
}

detect_cli() {
    local tool=$1 candidate rc
    shift
    resolved=""
    for candidate in "$(type -P "$tool" || true)" "$@"; do
        [ -n "$candidate" ] && [ -f "$candidate" ] || continue
        if [ ! -x "$candidate" ]; then
            note "Found $tool without execute permission."
            continue
        fi
        if "$candidate" --version > "$tmp/$tool-version.log" 2>&1; then
            resolved="$candidate"
            return 0
        else
            rc=$?
            note "Could not start $tool (exit=$rc)."
        fi
    done
    note "No working $tool found on PATH."
    fetch_cli "$tool" || return 1
    if "$tmp/bin/$tool" --version >"$tmp/$tool-version.log" 2>&1; then
        resolved="$tmp/bin/$tool"
    else
        rc=$?
        note "Downloaded $tool failed (exit=$rc). Check macOS compatibility and device policies."
        return 1
    fi
}

arch=$(uname -m)
mkdir "$tmp/bin"
run_preflight() {
    local py=$1
    if ! TMPDIR="$tmp" "$py" -I -S "$folder/t9_probe.py" > "$tmp/probe.log" 2>&1; then
        if grep -q '^T9 check failed' "$tmp/probe.log"; then
            grep '^T9 check failed' "$tmp/probe.log" | tee -a "$report"
        else
            note "T9 check failed · ISO-PYTHON. Check the extracted files and Python 3."
        fi
        return 1
    fi
    if ! grep -q '^T9 offline isolation passed' "$tmp/probe.log"; then
        note "T9 check failed · ISO-VERIFY. Missing success marker."
        return 1
    fi
    grep '^T9 offline isolation passed' "$tmp/probe.log" | tee -a "$report"
}

if [ "${1:-}" = --t10-setup ]; then
    # Reuse the version-pinned, checksum-verified downloads. Do not run T0 or T9.
    . "$folder/t10_setup.sh"
    exit 0
fi

if [ "${1:-}" = --t9 ] || [ "${1:-}" = --t9-check ] || [ "${1:-}" = --t9-network ]; then
    os_version=$(/usr/bin/sw_vers -productVersion 2>/dev/null || true)
    case "$os_version" in ""|*[!0-9.]*) os_version=unknown ;; esac
    note "Mem / ${arch} / macOS ${os_version} · Checking isolation."
    preflight=no
    if command -v python3 >/dev/null && python3 -I -S -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1; then
        run_preflight "$(type -P python3)" || exit 1
        preflight=yes
    fi
    if [ "${1:-}" = --t9-network ]; then
        if [ "$preflight" != yes ]; then
            note "Network diagnostics require Python 3.9 or newer."
            exit 2
        fi
        note "This sends two anonymous HTTPS requests to chatgpt.com. No login or model calls."
        if ! confirm_action "Run curl once inside and once outside the sandbox?"; then exit 2; fi
        if TMPDIR="$tmp" python3 -I -S "$folder/t9_probe.py" --network >"$tmp/net.log" 2>&1 &&
           grep -Eq '^NET-HTTPS host=[A-Z0-9]+ sandbox=[A-Z0-9]+$' "$tmp/net.log"; then
            grep -E '^NET-HTTPS host=[A-Z0-9]+ sandbox=[A-Z0-9]+$' "$tmp/net.log" | tee -a "$report"
            exit 0
        fi
        note "Network diagnostics incomplete."
        exit 1
    fi
    if [ "${1:-}" = --t9-check ]; then
        if [ "$preflight" != yes ]; then
            note "Offline checks need Python 3.9 or newer. Nothing was downloaded."
            exit 2
        fi
        exit 0
    fi
    note "This uses synthetic data, local Git and up to two live Codex sessions. Your vault stays untouched."
    if ! git --version >/dev/null 2>&1; then
        note "Install Git to continue."
        exit 2
    fi
    if ! detect_cli uv "$HOME/.cargo/bin/uv"; then
        note "Cannot start uv."
        exit 2
    fi
    uv_bin=$resolved
    if ! confirm_action "Prepare a temporary environment from uv.lock? This may download Python and dependencies."; then exit 2; fi
    tool_root=$(cd "$folder/.." && pwd -P)
    export UV_PROJECT_ENVIRONMENT="$tmp/venv" UV_CACHE_DIR="$tmp/uv-cache" UV_PYTHON_INSTALL_DIR="$tmp/python"
    if ! (cd "$tool_root" && "$uv_bin" sync --locked --no-dev); then
        note "Dependency setup failed before any model calls."
        exit 1
    fi
    if [ "$preflight" != yes ]; then
        run_preflight "$tmp/venv/bin/python" || exit 1
    fi
    if ! detect_cli codex "/Applications/Codex.app/Contents/Resources/codex" "$HOME/Applications/Codex.app/Contents/Resources/codex"; then
        note "Cannot start Codex."
        exit 2
    fi
    export TMPDIR="$tmp"
    "$tmp/venv/bin/python" -I "$folder/t9.py" --codex "$resolved" --report "$report" --client "${2:-chatgpt}"
    exit 0
fi
