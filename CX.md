# Parallel Codex tasks

The dotfiles `.bashrc` makes `~/projects/dotfiles/bin/cx` available automatically.
Install Python 3.9+, Git, tmux and the Codex CLI on each machine.
Use a shell in the project's tmux session, starting in the primary Git checkout.

```sh
cx retention
# Switch back to your original shell to start another independent task.
cx performance
cx list
```

Each new task starts at the primary checkout's latest commit. For example,
`cx retention` creates `<repo>/.worktrees/retention` on branch
`feature/retention` and opens Codex in a window named `retention`. Local edits,
ignored configuration and dependencies stay behind. Ports and external services
are shared. Use letters, numbers, underscores and hyphens in task names.
The command names and `help` are reserved.

When needed, cx adds `/.worktrees/` to the repository's local Git exclude
file (`.git/info/exclude`). The project's tracked `.gitignore` stays unchanged.
Existing sibling tasks remain available at their original paths until cleanup.

Run the same command again to focus a pane in that directory on this tmux
server. If the pane is gone, it starts a new Codex chat in the same worktree.
Exit Codex with Ctrl-D or `/exit`, then return to the original shell. When
Codex exits successfully, cx runs `git add -A` and makes a local commit
named `cx: TASK` on the task branch if there are changes. This includes
edits, deletions and non-ignored new files, even ones you made outside
Codex. Keep private files out of the worktree or ignore them before exiting.
You can still make descriptive commits during a session.

The automatic commit only applies to interactive sessions launched by
`cx TASK`. A failed exit, changed branch or pending merge leaves the changes
for you to inspect. If a commit fails, check `git status` in the task
worktree, fix the problem and commit or reopen the task and exit again.

```sh
cx review retention
cx finish retention
cx cleanup
```

- Review compares the task with its original local branch using `codex exec review`.
  Run it before finish. If the task has no changes since the common ancestor,
  cx prints `REVIEW SKIPPED`, preserves the last report and exits 0 without running Codex.
  Otherwise it prints up to five finding titles or a clean verdict. When cx
  cannot classify the verdict, it shows up to 800 characters of the reviewer’s
  explanation under `REVIEW SUMMARY`. The exit status is 0 for a clean review,
  1 for findings or a blocked review, and 2 for a summary or failed run.
  Use the printed path to read the full report. The latest report
  lives in the worktree’s Git metadata until cleanup. Review does not gate finish.
- Finish updates that branch locally by fast-forward only. It requires clean
  checkouts. If the branches diverged, merge the original branch into the task
  from its worktree, resolve conflicts, test and review again before finishing.
- Cleanup scans **all** cx tasks for this repository. It removes worktrees and
  local task branches already included in the checked-out original branch,
  including tasks with no new commits. It skips local changes and untracked files.
  Cleanup discards ignored top-level `.venv/`, `.pytest_cache/`, `.ruff_cache/`
  and ignored `__pycache__/` directories. It copies an ignored top-level `tmp/`
  to a private directory under the primary Git directory and prints the path.
  Review and remove saved copies when no longer needed. Other ignored files
  such as `.env` still block cleanup.
  Pane detection only covers the current tmux server and uses each pane's
  working directory. Close any other processes using the worktrees first.

Nothing is pushed. Run `bash tests/test_cx.sh` in the dotfiles checkout for an isolated
test using Git, tmux and a stand-in for Codex.
