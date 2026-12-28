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
if [ "$#" -gt 0 ]; then echo "$*"; exit; fi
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
if "$cx" finish alpha; then exit 1; fi
git -C "$task" add file
git -C "$task" commit -qm test
"$cx" review alpha | grep -Fx 'review --base refs/heads/main'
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
"$cx" review beta | grep -Fx 'review --base refs/heads/main'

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
"$cx" review autosave | grep -Fx 'review --base refs/heads/main'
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
echo PASS
