# Sourced only from the Mac launcher. No push, model call, import or global Git edits.
t10_stop() { note "T10-SETUP STOP $1"; exit 1; }
base="$HOME/MemPersonal"
local_config="$HOME/.config/mem"

vault="$base/agent-memory"
pilot="$base/pilot"
note "Install to ~/MemPersonal with settings in ~/.config/mem. Setup clones a private vault without pushing."
note "Setup keeps mem, gh and Codex and may download Python and dependencies. No chat history or model access."
for item in "$base" "$local_config"; do
    if [ -e "$item" ] || [ -L "$item" ]; then t10_stop "EXISTS Existing installation or configuration found. Nothing overwritten."; fi
done
if [ -L "$HOME/.config" ]; then t10_stop "CONFIG Check the .config symlink."; fi
command -v git >/dev/null && git --version >/dev/null || t10_stop GIT
if ! confirm_action "Install on this authorized device and clone your private agent-memory repository?"; then exit 2; fi
detect_cli uv "$HOME/.cargo/bin/uv" || t10_stop UV
uv_bin="$resolved"
detect_cli gh "$HOME/bin/gh" || t10_stop GH
gh_bin="$resolved"
if ! "$gh_bin" auth status --hostname github.com >/dev/null 2>&1; then
    if ! confirm_action "Sign in through GitHub in your browser? GitHub CLI manages credentials locally."; then exit 2; fi
    "$gh_bin" auth login --hostname github.com --git-protocol https --web --skip-ssh-key || t10_stop GH_LOGIN
fi
account=$("$gh_bin" api user --jq .login) || t10_stop GH_LOGIN
[[ "$account" =~ ^[A-Za-z0-9][A-Za-z0-9-]{0,38}$ ]] || t10_stop "ACCOUNT Check your active GitHub account."
origin="https://github.com/$account/agent-memory.git"
repo=$("$gh_bin" api "repos/$account/agent-memory" --jq 'if .private and .visibility == "private" and .permissions.push and .default_branch == "main" then .full_name else "invalid" end') || t10_stop GH_REPO
[ "$repo" = "$account/agent-memory" ] || t10_stop "REPO Verify privacy, main and push access."
note "T10-SETUP PRIVATE $account/agent-memory"
detect_cli codex "/Applications/Codex.app/Contents/Resources/codex" "$HOME/Applications/Codex.app/Contents/Resources/codex" || t10_stop CODEX
codex_bin="$resolved"
tool_root=$(cd "$folder/.." && pwd -P)
# Reject url.insteadOf rewrites before fetching. Limit gh's helper to GitHub.
[ "$(git ls-remote --get-url "$origin")" = "$origin" ] || t10_stop URL
mkdir -m 700 "$base" || t10_stop BASE
mkdir -m 700 "$base/bin"
for tool in gh codex; do
    if [ "$tool" = gh ]; then src=$gh_bin; else src=$codex_bin; fi
    if [ "$src" = "$tmp/bin/$tool" ]; then
        cp "$src" "$base/bin/$tool"
        chmod 700 "$base/bin/$tool"
    else
        ln -s "$src" "$base/bin/$tool"
    fi
done
export PATH="$base/bin:$PATH"
export UV_PROJECT_ENVIRONMENT="$base/venv"
(cd "$tool_root" && "$uv_bin" sync --locked --no-dev --no-editable) || t10_stop INSTALL
ln -s "$base/venv/bin/mem" "$base/bin/mem"
helper='!"$HOME/MemPersonal/bin/gh" auth git-credential'
key=credential.https://github.com.helper
git -c "$key=" -c "$key=$helper" clone --quiet --branch main --single-branch "$origin" "$vault" || t10_stop CLONE
git -C "$vault" config --local --add "$key" ""
git -C "$vault" config --local --add "$key" "$helper"
[ "$(git -C "$vault" remote get-url --all origin)" = "$origin" ] &&
    [ "$(git -C "$vault" remote get-url --push --all origin)" = "$origin" ] || t10_stop REMOTE
[ -z "$(git -C "$vault" status --porcelain -uall)" ] || t10_stop DIRTY
git init -q -b main "$pilot" || t10_stop PILOT
git -C "$pilot" -c user.name=mem -c user.email=mem@localhost commit --allow-empty -qm "Start personal pilot" || t10_stop COMMIT
cd "$pilot"
"$base/bin/mem" init "$vault" >/dev/null || t10_stop INIT
"$base/venv/bin/python" -I - "$base/bin/codex" <<'PY' || t10_stop CONFIG
import json, sys
from pathlib import Path
root = Path.home()/".config/mem"
auth = root/"codex-home"
auth.mkdir(mode=0o700)
with (auth/"config.toml").open("x") as f:
    f.write('cli_auth_credentials_store = "file"\n')
with (root/"config.toml").open("a") as f:
    f.write('[codex]\nexecutable = '+json.dumps(sys.argv[1])+'\n')
PY
"$base/bin/mem" link personal >/dev/null || t10_stop LINK
"$base/bin/mem" doctor || t10_stop DOCTOR
note "T10-SETUP READY · Linked personal. No Codex sign-in or memory upload."
