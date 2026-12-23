# Find lost work across Nornir's submodules

List every change in a Nornir checkout that exists only on your disk, in the umbrella and every package, before you
delete the clone, re-clone, move to another computer, or run `update-submodules.ps1`. These steps report; they
change nothing.

A Nornir checkout is the umbrella repository plus one git repository per package (see
[Ship a Nornir change across submodules](ship-a-nornir-change-across-submodules.md) for the list and branches).
`git status` in the umbrella shows at most that a package changed, not what changed or whether it is on GitHub.
Work hides in these places:

| Where | What it looks like |
|---|---|
| Uncommitted files | `git status` inside the package |
| Commits on no remote branch | committed but never pushed, or pushed to a branch since deleted |
| Commits made on a detached HEAD | after `git submodule update` a package has no branch checked out; commits made there belong to no branch and are found only through the reflog |
| Unmerged branches | a feature or agent branch (`cursor/*`, `wip/*`) never merged into the work branch |
| Stashes | `git stash list` inside the package |
| Extra worktrees | e.g. `.claude/worktrees/*` under the umbrella |
| Unrecorded pointers | a package commit that the umbrella does not record (`+` in `git submodule status`) |

Run everything from the umbrella folder in Git Bash (or any bash). A PowerShell version of the first loop follows it.

## Steps

1. **Fetch**, so that work another clone already pushed does not show as missing:

   ```bash
   git fetch --recurse-submodules=yes
   ```

2. **Uncommitted files and unpushed commits**, per repository. A repository is printed only if it has either:

   ```bash
   for r in . $(git config -f .gitmodules --get-regexp 'path$' | awk '{print $2}'); do
     s=$(git -C $r status --porcelain=v1)
     a=$(git -C $r log --oneline --branches --not --remotes)
     if [ -n "$s$a" ]; then echo "== $r [$(git -C $r rev-parse --abbrev-ref HEAD)]"; echo "$s"; echo "$a"; fi
   done
   ```

   `--branches --not --remotes` lists commits on any local branch that no remote branch holds. It also works where a
   branch has no upstream or the package is on a detached HEAD, where `@{u}..HEAD` fails (see Troubleshooting).
   `HEAD` printed as the branch name means a detached HEAD: go on to step 4 for that package.

   The same in PowerShell:

   ```powershell
   foreach ($r in @('.') + (git config -f .gitmodules --get-regexp 'path$' | ForEach-Object { ($_ -split ' ')[1] })) {
     $s = git -C $r status --porcelain=v1
     $a = git -C $r log --oneline --branches --not --remotes
     if ($s -or $a) { "== $r [$(git -C $r rev-parse --abbrev-ref HEAD)]"; $s; $a }
   }
   ```

3. **Unmerged branches, stashes and worktrees**:

   ```bash
   for r in . $(git config -f .gitmodules --get-regexp 'path$' | awk '{print $2}'); do
     b=$(git config -f .gitmodules submodule.$r.branch || echo dev)
     echo "== $r [$b]"
     git -C $r branch -a --no-merged origin/$b --format='%(refname:short)' | grep -v '^origin$'
     git -C $r stash list
     git -C $r worktree list
   done
   ```

   The umbrella has no `branch =` line, so it falls back to `dev`, its work branch. Read the output this way:

   - The work branch itself (`dev`, `master` or `main`) listed as unmerged means it holds commits not yet pushed:
     step 2 already showed them.
   - `origin/master` or `origin/gh-pages` listed is normal in some packages: `gh-pages` publishes documentation and
     is never merged.
   - A local branch, `wip/*`, `cursor/*` or another `origin/*` branch is a candidate: look at it with
     `git -C <repo> log --oneline origin/<work branch>..<branch>`.
   - `worktree list` inside a package prints the package's own folder under `.git/modules/`; that line is not an
     extra worktree. For every other worktree, run:

     ```bash
     git -C <worktree> status --short
     git -C <worktree> log --oneline --branches --not --remotes
     ```

4. **Commits left behind on a detached HEAD.** For each package that showed `HEAD` in step 2, or that you remember
   committing in without switching to its branch, read its reflog:

   ```bash
   git -C <repo> reflog -n 30 --date=relative
   ```

   A line `checkout: moving from <sha> to dev` after a `commit:` line is the sign. Check whether that commit is on any
   branch:

   ```bash
   git -C <repo> branch -a --contains <sha>
   ```

   No output means the commit is on no branch. Reflog entries for commits on no branch expire after 30 days by default
   (`gc.reflogExpireUnreachable`), and `git gc` then deletes the commit.

5. **Pointers the umbrella does not record**:

   ```bash
   git submodule status
   ```

   A line starting with `+` means the package's checked-out commit differs from the one the umbrella records. Then
   check that every commit the umbrella does record is on GitHub:

   ```bash
   for r in $(git config -f .gitmodules --get-regexp 'path$' | awk '{print $2}'); do sha=$(git ls-tree HEAD $r | awk '{print $3}'); git -C $r branch -r --contains $sha 2>/dev/null | grep -qv HEAD || echo "NOT ON REMOTE: $r $sha"; done
   ```

   A `NOT ON REMOTE` line means a clone of the umbrella cannot check that package out.

6. **Decide, then act.** Each finding belongs to someone: check `git -C <repo> log -3 --format='%h %an %ar %s'
   <branch>` before you treat it as yours. The checkout may be shared with other people or agent sessions; ask its
   owner before you push, merge, pop a stash, prune a worktree or delete a branch. To keep your own work, follow
   [Ship a Nornir change across submodules](ship-a-nornir-change-across-submodules.md); to bring a detached package
   back onto its branch, [Update a Nornir checkout to the latest submodule tips](update-a-nornir-checkout-to-the-latest-submodule-tips.md).

## Troubleshooting

| Message | Cause | Fix |
|---|---|---|
| `fatal: HEAD does not point to a branch` | `@{u}` used in a package on a detached HEAD. | Use `--branches --not --remotes` (step 2) and the reflog (step 4). |
| `fatal: no upstream configured for branch '<name>'` | `@{u}` used on a branch that tracks no remote branch. | Same as above; the branch's commits show in step 2. |
| `fatal: malformed object name origin/<branch>` | The package has no remote branch of that name, or you have not fetched. | Run step 1; check the `branch =` line in `.gitmodules`. |
| `NOT ON REMOTE: <package> <sha>` | The umbrella records a package commit that was never pushed. | Push that package's branch first, then the umbrella ([Ship a Nornir change across submodules](ship-a-nornir-change-across-submodules.md)). |
| `Refusing to update; nothing was changed. Fix these first (commit and push, or discard):` from `update-submodules.ps1`, then lines such as `<package>: HEAD has <n> commit(s) not on any origin branch` | A package has uncommitted changes or commits not on its remote branch. | Find them with steps 2 and 3, then push or discard them (ask if they are not yours). |
