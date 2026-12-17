#!/bin/bash
# Run with bash. Generated standalone version embeds the two helpers below.
set -eu
if [ "$(uname -s)" != Darwin ]; then
    echo "请在目标 Mac 的终端运行此脚本。"
    exit 1
fi
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
here="$(cd "$(dirname "$0")" && pwd)"
work=$(mktemp -d "${TMPDIR:-/tmp}/mem-check.XXXXXXXX")
trap 'rm -f "$work/t0.py" "$work/create-private-repos.sh"; rmdir "$work" 2>/dev/null || true' EXIT
# HELPERS
cd "$work"
gh_result=未完成
model_result=未完成
echo "1. 核对 M0n4GPT 并创建缺失的两个私有仓库，不上传内容"
if ! command -v gh >/dev/null; then
    echo "找不到 GitHub CLI (gh)。"
elif bash "$here/create-private-repos.sh"; then
    gh_result=通过
else
    echo "请核对 gh 授权和上方提示。继续独立验证 Codex。"
fi
echo "2. 在独立临时目录运行 Codex 批处理验证，最多 4 次合成请求"
if command -v python3 >/dev/null && python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))'; then
    py=(python3)
elif command -v uv >/dev/null; then
    py=(uv run --offline --no-project --python '>=3.11' python)
else
    py=()
fi
if [ "${#py[@]}" -eq 0 ]; then
    echo "找不到 Python 3.9+ 或 uv。"
elif ! command -v codex >/dev/null || ! command -v git >/dev/null; then
    echo "需要 Codex CLI 和 Git。"
elif "${py[@]}" "$here/t0.py" && "${py[@]}" "$here/t0.py" --agent codex; then
    model_result=通过
fi
printf '\n私库核验 %s\nCodex 批处理 %s\n' "$gh_result" "$model_result"
[ "$gh_result" = 通过 ] && [ "$model_result" = 通过 ]
