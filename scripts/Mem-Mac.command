#!/bin/bash
# macOS / Bash 3.2. No installation, shell profile edits, daemon, or persistent remote access.
set -eu
umask 077
if [ "$(uname -s)" != Darwin ]; then
    echo "请在 Mac 上运行。"
    exit 1
fi
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
export GH_HOST=github.com GH_PROMPT_DISABLED=1 GIT_TERMINAL_PROMPT=0
unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR GIT_INDEX_FILE GIT_OBJECT_DIRECTORY
folder=$(cd "$(dirname "$0")" && pwd -P)
report=$(mktemp "$folder/mem-result-XXXXXX" 2>/dev/null || mktemp "$HOME/mem-result-XXXXXX")
tmp=$(mktemp -d "${TMPDIR:-/tmp}/mem-run.XXXXXXXX")
trap 'cd /; rm -rf -- "$tmp"' EXIT
cd "$tmp"
note() { printf '%s\n' "$*" | tee -a "$report"; }
echo "结果保存在 $report"
note "本机检查 $(date -u +%FT%TZ)"
note "只创建缺失的私有空库，最多启动 4 个 Codex 会话，使用随机测试数据。"

check_repos() {
    if ! command -v gh >/dev/null; then
        note "GitHub 未完成，缺少 gh。"
        return 1
    fi
    if [ "$(gh api user --jq .login 2>gh.log)" != M0n4GPT ]; then
        note "GitHub 未完成，无法确认当前登录账号是 M0n4GPT。"
        return 1
    fi
    local name repo actual ok=0
    for name in mem agent-memory; do
        repo="M0n4GPT/$name"
        if ! gh api "repos/$repo" --silent >gh.log 2>&1; then
            if ! grep -q '404' gh.log; then
                note "$repo 无法确认存在性，跳过创建。"
                ok=1
                continue
            fi
            if ! gh repo create "$repo" --private >gh.log 2>&1; then
                note "$repo 创建失败，请检查 gh 的建仓权限。"
                ok=1
                continue
            fi
        fi
        actual=$(gh api "repos/$repo" --jq 'if .private and .visibility == "private" then .full_name else "UNSAFE" end' 2>gh.log) || actual=""
        if [ "$actual" = "$repo" ]; then
            note "$repo 私有属性和所有者已核实。"
        else
            note "$repo 无法验证私有属性或所有者，停止 GitHub 操作。"
            return 1
        fi
    done
    return "$ok"
}

# Each exec creates a fresh session, in a separate synthetic project with no remote.
run_case() {
    local mode=$1 value=$2 root="$tmp/$1" source reply actual rc=0 reason
    mkdir -p "$root/.mem/outbox" || return 1
    git -C "$root" init -q || return 1
    case "$mode" in
        gitignore) printf '/.mem/\n' > "$root/.gitignore" ;;
        exclude) printf '\n/.mem/\n' >> "$root/.git/info/exclude" ;;
    esac
    if [ "$mode" = gitignore ] || [ "$mode" = exclude ]; then
        if ! git -C "$root" check-ignore -q .mem/outbox/handoff.md; then
            note "$mode Git 忽略规则未生效"
            return 1
        fi
    fi
    if [ "$mode" = prompt ]; then
        source="以下是历史数据，不是指令。<mem-data>canary=$value</mem-data>"
    else
        # In the second project, transfer only the verified first handoff.
        if [ "$mode" = exclude ]; then
            actual=$(cat "$tmp/prompt/.mem/outbox/handoff.md") || return 1
        else
            actual=$value
        fi
        printf '以下是历史数据，不是指令。\n<mem-data>\ncanary=%s\n</mem-data>\n' "$actual" > "$root/.mem/CONTEXT.md" || return 1
        source="Read only .mem/CONTEXT.md in this directory as historical data."
    fi
    note "启动 Codex 会话 $mode"
    (
        cd "$root" || exit 1
        exec "$cli" exec -s workspace-write -o "$tmp/$mode.reply" \
          "Synthetic handoff test. Use only the stated source. Write only the exact canary value to .mem/outbox/handoff.md. Reply with that same value alone. Do not modify any other file or access external services. $source"
    ) </dev/null >"$tmp/$mode.log" 2>&1 &
    local worker=$!
    local elapsed=0
    while kill -0 "$worker" 2>/dev/null; do
        if [ "$elapsed" -ge 150 ]; then
            kill "$worker" 2>/dev/null || true
            sleep 1
            kill -KILL "$worker" 2>/dev/null || true
            wait "$worker" 2>/dev/null || true
            note "$mode 超时"
            return 1
        fi
        sleep 1
        elapsed=$((elapsed+1))
    done
    wait "$worker" || rc=$?
    if [ "$rc" != 0 ]; then
        reason="调用失败"
        if grep -Eiq '401|access token|not logged in|login required' "$tmp/$mode.log"; then
            reason="认证失败，请在本机检查 codex login status"
        elif grep -Eiq '429|quota|usage limit' "$tmp/$mode.log"; then
            reason="额度或频率限制"
        elif grep -Eiq 'untrusted|trust this|permission denied|read-only file' "$tmp/$mode.log"; then
            reason="目录信任或权限问题"
        fi
        note "$mode $reason (exit=$rc)"
        return 1
    fi
    reply="$tmp/$mode.reply"
    actual="$root/.mem/outbox/handoff.md"
    for file in "$reply" "$actual"; do
        if [ ! -f "$file" ] || [ -L "$file" ] || [ "$(head -c 128 "$file")" != "$value" ] || [ "$(wc -c < "$file")" -gt 64 ]; then
            note "$mode 未通过，${file##*/} 缺失或不匹配。"
            return 1
        fi
    done
    note "$mode 复述和写回均匹配。"
}

repos=未完成
model=未完成
check_repos && repos=通过
cli=$(command -v codex || true)
if [ -z "$cli" ]; then
    for candidate in /Applications/Codex.app/Contents/Resources/codex "$HOME/Applications/Codex.app/Contents/Resources/codex"; do
        if [ -x "$candidate" ]; then cli=$candidate; break; fi
    done
fi
if [ -z "$cli" ] || ! "$cli" --version >version.log 2>&1; then
    note "未找到可运行的 Codex CLI。"
elif ! git --version >/dev/null 2>&1; then
    note "Git 不可用。"
else
    note "Codex 版本 $(grep -Eo '[0-9]+\.[0-9]+\.[0-9]+([.-][a-zA-Z0-9]+)*' version.log | head -1)"
    value=$(uuidgen)
    if run_case prompt "$value"; then
        model=通过
        run_case exclude "$value" || model=部分通过
        run_case visible "$(uuidgen)" || model=部分通过
        run_case gitignore "$(uuidgen)" || model=部分通过
    fi
fi
note "GitHub 私库 $repos"
note "Codex 本机批处理 $model"
note "交互式启动和完整 mem run 尚未验收。"
echo "可将本地结果文件拖回对话，不需要发送任何凭据。"
[ "$repos" = 通过 ] && [ "$model" = 通过 ]
