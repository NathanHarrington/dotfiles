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
case "${PWD##*/}" in
    autosave|failure|switched|conflict)
        touch ../ready
        read -r || exit 0
        exit 1 ;;
esac
exec sleep 90
EOF
chmod +x "$tmp/codex"
git init -q -b main "$tmp/my repo"
cd "$tmp/my repo"
git config user.name test
git config user.email test@example.org
printf '%s\n' cache .venv/ .pytest_cache/ .ruff_cache/ __pycache__/ tmp/ .env > .gitignore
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
"$cx" review alpha >"$tmp/out"
grep -F 'REVIEW SKIPPED | NO CHANGES' "$tmp/out"
report="$(git -C "$task" rev-parse --absolute-git-dir)/cx-review.txt"
test ! -e "$report"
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
check_review '[P1] Fix order filtering — /example/orders.py:12
Long explanation
- [P2] Batch the queries' 0 1 'REVIEW FOUND 2 ISSUES'
grep -Fx 'Fix order filtering. Batch the queries.' "$tmp/out"
if grep -F 'Long explanation' "$tmp/out"; then exit 1; fi
grep -F 'Long explanation' "$(git -C "$task" rev-parse --absolute-git-dir)/cx-review.txt"
check_review 'Filtering can hide valid orders.
Results can also arrive late.

Full review comments:
- [P1] Fix filtering — /example/orders.py:12
  Long explanation' 0 1 'REVIEW FOUND 1 ISSUE'
grep -Fx 'Filtering can hide valid orders. Results can also arrive late.' "$tmp/out"
if grep -F 'Fix filtering' "$tmp/out"; then exit 1; fi
check_review '{"findings":[{"title":"Fix ordering"}],"overall_explanation":"Orders appear out of sequence."}' 0 1 'REVIEW FOUND 1 ISSUE'
grep -Fx 'Orders appear out of sequence.' "$tmp/out"
grep -F 'Fix ordering' "$report"
check_review '{"findings":[],"overall_correctness":"patch is correct"}' 0 0 'REVIEW PASSED'
check_review 'All 78 tests passed.
PostgreSQL could not start.' 0 2 'REVIEW SUMMARY'
grep -Fx 'All 78 tests passed. PostgreSQL could not start.' "$tmp/out"
check_review '{"findings":[],"overall_explanation":"Database checks were skipped."}' 0 2 'REVIEW SUMMARY'
grep -Fx 'Database checks were skipped.' "$tmp/out"
check_review '' 0 2 'REVIEW FAILED'
check_review 'No findings.' 7 2 'REVIEW FAILED'
"$cx" cleanup | grep 'unmerged commits'
touch "$task/cache"
"$cx" finish alpha
test -f file
check_review 'Should not run' 0 0 'REVIEW SKIPPED | NO CHANGES'
grep -F 'Database checks were skipped.' "$report"
mkdir -p "$task"/{.venv,.pytest_cache,.ruff_cache,tmp/review,src/__pycache__}
touch "$task"/{.venv,.pytest_cache,.ruff_cache,src/__pycache__}/generated
echo keep > "$task/tmp/review/local notes"
ln -s "$tmp" "$task/tmp/link"
"$cx" cleanup | grep 'ignored files'
rm "$task/cache"
touch "$task/.env"
"$cx" cleanup | grep '.env'
test -f "$task/tmp/review/local notes"
test -z "$(find .git -name 'cx-alpha-*')"
rm "$task/.env"
touch "$task/pending"
"$cx" cleanup | grep 'local changes'
rm "$task/pending"
"$cx" cleanup > "$tmp/out"
backup=$(sed -n 's/^Saved ignored tmp\/ in //p' "$tmp/out")
test "$(cat "$backup/review/local notes")" = keep
test -L "$backup/link"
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
"$cx" review beta | grep 'REVIEW SKIPPED | NO CHANGES'
echo change > "$tmp/my repo-beta/task"
git -C "$tmp/my repo-beta" add task
git -C "$tmp/my repo-beta" commit -qm change
"$cx" review beta | grep "REVIEW PASSED"

launch() {
    task="$PWD/.worktrees/$1"
    "$cx" "$1"
    for _ in {1..100}; do
        if test -f .worktrees/ready; then
            rm .worktrees/ready
            return
        fi
        sleep .05
    done
    return 1
}
leave() {
    server send-keys -t "project:$1" "$2"
    for _ in {1..100}; do
        if ! server list-windows -F '#{window_name}' | grep -Fxq "$1"; then return; fi
        sleep .05
    done
    return 1
}
base=$(git rev-parse HEAD)
launch autosave
echo staged > "$task/new file"
git -C "$task" add "new file"
echo final > "$task/new file"
rm "$task/file"
touch "$task/cache" "$task/untracked"
leave autosave C-d
test "$(git show 'feature/autosave:new file')" = final
test "$(git ls-tree --name-only feature/autosave)" = $'.gitignore\nnew file\nuntracked'
test "$(git rev-parse HEAD)" = "$base"
"$cx" review autosave | grep 'REVIEW PASSED'
launch autosave
leave autosave C-d
test "$(git rev-parse feature/autosave^)" = "$base"
"$cx" finish autosave
for name in failure switched conflict; do
    launch "$name"
    touch "$task/pending"
    key=C-d
    case "$name" in
        failure) key=Enter ;;
        switched) git -C "$task" switch -qc unexpected ;;
        conflict) git -C "$task" rev-parse HEAD > "$(git -C "$task" rev-parse --absolute-git-dir)/MERGE_HEAD" ;;
    esac
    leave "$name" "$key"
    test "$(git -C "$task" status --porcelain)" = '?? pending'
done
if command -v git-crypt >/dev/null; then
    git init -q -b main "$tmp/encrypted repo"
    cd "$tmp/encrypted repo"
    git config user.name test
    git config user.email test@example.org
    git-crypt init
    git-crypt init -k extra
    printf '%s\n' '* filter=git-crypt diff=git-crypt' '.gitattributes !filter !diff' \
        'second filter=git-crypt-extra diff=git-crypt-extra' > .gitattributes
    echo original > secret
    echo another > second
    git add .
    git commit -qm encrypted
    git branch feature/existing
    if "$cx" existing; then exit 1; fi
    test "$(git rev-parse feature/existing)" = "$(git rev-parse HEAD)"
    mv .git/git-crypt/keys/default "$tmp/key"
    if "$cx" locked; then exit 1; fi
    test -z "$(git branch --list feature/locked)"
    # A valid but unrelated key causes checkout to fail after worktree creation.
    git-crypt keygen "$tmp/wrong-key"
    cp "$tmp/wrong-key" .git/git-crypt/keys/default
    if "$cx" broken; then exit 1; fi
    mv "$tmp/key" .git/git-crypt/keys/default
    test ! -e .worktrees/broken
    test -z "$(git branch --list feature/broken)"
    test "$(git worktree list | wc -l)" = 1
    launch autosave
    test "$(cat "$task/secret")" = original
    test "$(cat "$task/second")" = another
    keys="$(git -C "$task" rev-parse --absolute-git-dir)/git-crypt/keys"
    test -L "$keys/default"
    test "$keys/default" -ef .git/git-crypt/keys/default
    echo changed > "$task/secret"
    leave autosave C-d
    git show feature/autosave:secret | grep -aq GITCRYPT
    "$cx" finish autosave
    test "$(cat secret)" = changed
    "$cx" cleanup
    test ! -e "$task"
    test -f .git/git-crypt/keys/default
    launch failure
    echo private > "$task/new"
    clean=$(git config filter.git-crypt.clean)
    git config filter.git-crypt.clean cat
    leave failure C-d
    test "$(git rev-parse feature/failure)" = "$(git rev-parse HEAD)"
    test -f "$task/new"
    git -C "$task" diff --cached --quiet
    launch failure
    git -C "$task" add new
    # Keep git add -A from transparently repairing the staged plaintext.
    git -C "$task" update-index --assume-unchanged new
    git config filter.git-crypt.clean "$clean"
    test "$(git -C "$task" show :new)" = private
    leave failure C-d
    test "$(git rev-parse feature/failure)" = "$(git rev-parse HEAD)"
else
    echo "SKIP encrypted worktrees (git-crypt unavailable)"
fi
echo PASS
