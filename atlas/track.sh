#!/bin/bash
# 選股紀錄存在 track 分支：pull 讀下來，push 只准往後加。舊內容有任何不同就拒絕寫入。
set -euo pipefail
cd "$(dirname "$0")/.."; F="picks.jsonl results.jsonl picks_us.jsonl results_us.jsonl fwd.jsonl"
if [ "$1" = pull ]; then
  # 分支裡還沒有的檔案，從空的開始
  rm -rf tracklog; git fetch -q --depth=1 origin track; mkdir tracklog; for f in $F; do git show "FETCH_HEAD:$f" > "tracklog/$f" 2>/dev/null || : > "tracklog/$f"; done; wc -l tracklog/*; exit 0
fi
[ -d tracklog ] || { echo "沒有讀到舊紀錄，不寫入"; exit 1; }
[ "${GITHUB_REF_NAME:-}" = "claude/relaxed-wozniak-nvxtgu" ] || { echo "不是正式分支，不寫入"; exit 0; }
W=$(mktemp -d); git fetch -q --depth=1 origin track; git worktree add -q --detach "$W" FETCH_HEAD
for f in $F; do
  [ -f "$W/$f" ] || : > "$W/$f"
  cmp -s <(head -c "$(stat -c %s "$W/$f")" "tracklog/$f") "$W/$f" || { echo "::error::$f 的舊內容被改過，拒絕寫入"; exit 1; }
  cp "tracklog/$f" "$W/$f"
done
cd "$W"; git add $F; git diff --cached --quiet && { echo "沒有新紀錄"; exit 0; }
git -c user.name="github-actions[bot]" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" commit -q -m "$(tail -qn 1 picks.jsonl picks_us.jsonl | sort | tail -n 1 | grep -o '"d":"[0-9-]*"' | cut -d'"' -f4) 選股紀錄"
git push -q origin HEAD:track; git log -1 --stat | tail -4
