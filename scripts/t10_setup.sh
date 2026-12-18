# Sourced only from the Mac launcher. No push, model call, import or global Git edits.
t10_stop() { note "T10-SETUP STOP $1"; exit 1; }
base="$HOME/MemPersonal"
local_config="$HOME/.config/mem"
origin="https://github.com/M0n4GPT/agent-memory.git"
vault="$base/agent-memory"
pilot="$base/pilot"
note "T10 · 新安装到 ~/MemPersonal，专用配置在 ~/.config/mem。只克隆私有记忆库，不推送。"
note "安装会保留 mem 和所需的 gh、Codex，可能下载 Python 与依赖。不会读取 ChatGPT 导出或请求模型。"
for item in "$base" "$local_config"; do
    if [ -e "$item" ] || [ -L "$item" ]; then t10_stop "EXISTS 已有安装或配置，请保留并核对，未覆盖。"; fi
done
if [ -L "$HOME/.config" ]; then t10_stop "CONFIG 请核对 .config 符号链接。"; fi
command -v git >/dev/null && git --version >/dev/null || t10_stop GIT
if ! confirm_action "在获准使用的个人设备上安装并克隆 M0n4GPT/agent-memory？"; then exit 2; fi
detect_cli uv "$HOME/.cargo/bin/uv" || t10_stop UV
uv_bin="$resolved"
detect_cli gh "$HOME/bin/gh" || t10_stop GH
gh_bin="$resolved"
if ! "$gh_bin" auth status --hostname github.com >/dev/null 2>&1; then
    if ! confirm_action "使用 GitHub 官方网页登录？凭据由 gh 在本机管理。"; then exit 2; fi
    "$gh_bin" auth login --hostname github.com --git-protocol https --web --skip-ssh-key || t10_stop GH_LOGIN
fi
account=$("$gh_bin" api user --jq .login) || t10_stop GH_LOGIN
[ "$account" = M0n4GPT ] || t10_stop "ACCOUNT 请核对当前 gh 账号。"
repo=$("$gh_bin" api repos/M0n4GPT/agent-memory --jq 'if .private and .visibility == "private" and .permissions.push and .default_branch == "main" then .full_name else "invalid" end') || t10_stop GH_REPO
[ "$repo" = "M0n4GPT/agent-memory" ] || t10_stop "REPO 无法确认私有属性、main 或写权限。"
note "T10-SETUP PRIVATE M0n4GPT/agent-memory"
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
note "T10-SETUP READY · 已绑定 personal。未登录 Codex，未上传记忆。"
