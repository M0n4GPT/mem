#!/bin/bash
# Run on a machine with GitHub CLI authorized as M0n4GPT. No content is uploaded.
set -eu
export GH_HOST=github.com
owner=M0n4GPT
if [ "$(gh api user --jq .login)" != "$owner" ]; then
    echo "Expected GitHub account M0n4GPT. No repositories created." >&2
    exit 1
fi
for name in mem agent-memory; do
    repo="$owner/$name"
    if ! gh api "repos/$repo" --silent 2>/dev/null; then
        gh repo create "$repo" --private
    fi
    actual=$(gh api "repos/$repo" --jq 'if .private and .visibility == "private" then .full_name else "NOT PRIVATE" end')
    if [ "$actual" != "$repo" ]; then
        echo "Cannot verify private ownership for $repo. Stopping." >&2
        exit 1
    fi
    echo "Verified private: $repo"
done
