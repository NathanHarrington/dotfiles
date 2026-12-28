#!/usr/bin/env bash
set -eu
cx=$(realpath "$(dirname "$0")/../bin/cx")
tmp=$(mktemp -d)
unset TMUX TMUX_PANE
server() { tmux -S "$tmp/socket" -f /dev/null "$@"; }
trap 'server kill-server 2>/dev/null || true; rm -rf "$tmp"' EXIT
export PATH="$tmp:$PATH" GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
cat >"$tmp/codex" <<'EOF'
#!/bin/sh
if [ "$#" -gt 0 ]; then
    [ "$1 $2 $3 $4 $5" = 'exec review --base refs/heads/main --output-last-message' ] || exit 9
    echo "verbose tool transcript" >&2
    printf '%s\n' "${REPORT-No findings.}" > "$6"
    exit "${STATUS-0}"
fi
exec sleep 90
EOF
chmod +x "$tmp/codex"
git init -q -b main "$tmp/my repo"
cd "$tmp/my repo"
git config user.name test
git config user.email test@example.org
echo cache > .gitignore
git add .
git commit -qm init
server new-session -d -s project 'sleep 90'
export TMUX=$(server display-message -p '#{socket_path},#{pid},0')
ln -s "$tmp" .worktrees
if "$cx" unsafe; then exit 1; fi
unlink .worktrees
"$cx" alpha
"$cx" beta
test -z "$(git status --porcelain)"
test "$(grep -Fxc '/.worktrees/' .git/info/exclude)" = 1
test ! -e "$tmp/my repo-alpha"
"$cx" alpha
test "$(server list-windows | wc -l)" = 3
test "$(server display-message -p "#{window_name}")" = alpha
"$cx" list | grep 'feature/alpha'
task="$PWD/.worktrees/alpha"
(cd "$task" && "$cx" list) | grep -F "$task"
test "$(server display-message -p -t project:alpha '#{pane_current_path}')" = "$task"
"$cx" cleanup | grep 'Skipping alpha'
server kill-window -t project:alpha
echo test > "$task/file"
if "$cx" review alpha >"$tmp/out" 2>&1; then exit 1; fi
grep 'REVIEW BLOCKED' "$tmp/out"
if "$cx" finish alpha; then exit 1; fi
git -C "$task" add file
git -C "$task" commit -qm test
check_review() {
    status=0
    REPORT="$1" STATUS="$2" "$cx" review alpha >"$tmp/out" 2>&1 || status=$?
    test "$status" = "$3"
    grep -F "=== $4" "$tmp/out"
}
check_review 'No findings.' 0 0 'REVIEW PASSED'
if grep -F 'verbose tool transcript' "$tmp/out"; then exit 1; fi
check_review '[P1] Fix order filtering
Long explanation
- [P2] Batch the queries' 0 1 'REVIEW FOUND 2 ISSUES'
grep -F '[P1] Fix order filtering' "$tmp/out"
if grep -F 'Long explanation' "$tmp/out"; then exit 1; fi
grep -F 'Long explanation' "$(git -C "$task" rev-parse --absolute-git-dir)/cx-review.txt"
check_review '{"findings":[{"title":"Fix ordering"}]}' 0 1 'REVIEW FOUND 1 ISSUE'
check_review '{"findings":[],"overall_correctness":"patch is correct"}' 0 0 'REVIEW PASSED'
check_review 'Unrecognized review text' 0 2 'REVIEW UNCLEAR'
check_review '' 0 2 'REVIEW FAILED'
check_review 'No findings.' 7 2 'REVIEW FAILED'
"$cx" cleanup | grep 'unmerged commits'
touch "$task/cache"
"$cx" finish alpha
test -f file
"$cx" cleanup | grep 'ignored files'
rm "$task/cache"
"$cx" cleanup
test ! -e "$task"
test -d "$PWD/.worktrees/beta"
if git show-ref --verify --quiet refs/heads/feature/alpha; then exit 1; fi
server kill-window -t project:beta
git -C "$PWD/.worktrees/beta" commit --allow-empty -qm diverged
if "$cx" finish beta; then exit 1; fi
test -f file
# Previously created tasks remain discoverable at their old paths.
git worktree move .worktrees/beta "$tmp/my repo-beta"
"$cx" list | grep -F "$tmp/my repo-beta"
"$cx" review beta | grep "REVIEW PASSED"
echo PASS
