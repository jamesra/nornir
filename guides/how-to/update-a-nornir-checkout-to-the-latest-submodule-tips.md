# Update a Nornir checkout to the latest pushed submodule tips

Move every Nornir package in your checkout to the newest commit pushed on its branch, and record the new pointers in
the umbrella.

Use this when a package was pushed but the umbrella's pointer was not moved (another machine, another session, the
[Cursor worker](run-the-cursor-worker.md)), so `git pull` alone leaves you on old package code. To get exactly what
the umbrella records, you need only `git pull` and `git submodule update --init`
([Ship a Nornir change across submodules](ship-a-nornir-change-across-submodules.md), last line of the steps).

% check: skip-inline update-submodules.ps1 is in the Nornir umbrella repo, which the checker does not search
The umbrella's `update-submodules.ps1` checks every package before it changes any. If one is not checked out, has
uncommitted changes to tracked files, or holds commits that are not on GitHub, the script lists every such package,
changes nothing and exits with code 1. Otherwise it puts each package on its branch (the `branch =` line in
`.gitmodules`, `dev` when there is none) and fast-forwards it to `origin/<branch>`. It never makes a merge commit, so
local work is never merged by accident.

## Steps

Run these from the umbrella root, in PowerShell 7 (Windows PowerShell 5.1 works too).

1. **Bring the umbrella up to date.** Commit or finish your own umbrella changes first.

   ```bash
   git pull --ff-only
   ```

2. **Run the update:**

   % check: skip update-submodules.ps1 is in the Nornir umbrella repo, which the checker does not search

   ```powershell
   .\update-submodules.ps1
   ```

   When every package passes, it prints one line per package (path, branch, new tip), then the umbrella's
   `git status -sb` and `git submodule status`. A `+` in that list marks each package that moved.
   `No submodule pointer changes relative to HEAD.` means nothing moved. Without `-Commit` it makes no umbrella
   commit.

3. **If it refused, clear each package it lists**, then run step 2 again. A refusal looks like this:

   ```text
   Refusing to update; nothing was changed. Fix these first (commit and push, or discard):
     nornir-buildmanager: uncommitted changes in 2 file(s)
     nornir-pyre: HEAD has 1 commit(s) not on any origin branch
   ```

   | Line | It means | Do this |
   |---|---|---|
   | `<package>: not initialized (run: git submodule update --init -- <package>)` | The package was never checked out. | Run the command it gives. |
   | `<package>: uncommitted changes in N file(s)` | Edits to tracked files (`git -C <package> status` lists them). Untracked files are not checked. | Yours: commit them on the package's branch and push. Not yours: stop and ask whoever made them. |
   | `<package>: HEAD has N commit(s) not on any origin branch` | The checked-out commits, detached or on a branch, are not on GitHub. | Yours: put them on the package's branch and push in the order in [Ship a Nornir change across submodules](ship-a-nornir-change-across-submodules.md), step 3. Not yours: stop and ask. |
   | `<package>: local <branch> has N commit(s) not on origin/<branch>` | The local branch holds unpushed commits, even if another commit is checked out. | As the row above. |
   | `<package>: git fetch origin failed` | No network, or no access to the package's GitHub repository. | Fix access, then run step 2 again. |
   | `<package>: origin/<branch> does not exist` | The branch named in `.gitmodules` is not on GitHub. | Ask the package's owner; don't edit `.gitmodules` to get past it. |

   Don't discard someone else's commits or edits to get past a refusal.

4. **Read what came in**, then test it:

   ```bash
   git diff --submodule=log
   ```

   Each moved package lists the new commits (`Submodule nornir-docker cc6d131..8ff6d50:` and one `>` line per
   commit). Run the tests for those packages: [Run the Nornir test suites](run-the-nornir-test-suites.md).

5. **Record the pointers**, naming the packages and the reason, and only the paths that moved:

   ```bash
   git commit -m "Update nornir-buildmanager, nornir-docker: pointers to the pushed tips" -- nornir-buildmanager nornir-docker
   ```

   % check: skip-inline update-submodules.ps1 is in the Nornir umbrella repo, which the checker does not search
   `.\update-submodules.ps1 -Commit` does this in one step, but stages every package path and `.gitmodules` under a
   default message (`-Message` sets another); use it only when every moved pointer is intended.

6. **Push the umbrella** with the check that every pointer is on GitHub, then watch its run:
   [Ship a Nornir change across submodules](ship-a-nornir-change-across-submodules.md), steps 5 and 6.

## Troubleshooting

| Message | Cause | Fix |
|---|---|---|
| `Refusing to update; nothing was changed.` | A package failed a check. | Step 3. |
| `error: The following untracked working tree files would be overwritten by checkout:` then `<package>: git switch <branch> failed` (or `... by merge:` then `<package>: git merge --ff-only origin/<branch> failed`) | An untracked file in the package is in the way; the checks don't look at untracked files. The script stopped there: packages before it (in path order) have already moved, later ones have not. | Move or delete the file if it is yours (ask if not), then run step 2 again. |
| `The following submodule paths contain changes that can not be found on any remote:` when you push | A pointer names a commit that is not on GitHub, for example one committed in the package after the update. | Push that package, then push the umbrella. |
| `M docs/_static/downloads/Pyre-<version>-Setup.exe` in the umbrella's status | Git LFS is not installed, so the installer shows as changed. | Not part of this update; leave it out of the commit. See [Your first change to Nornir](../tutorials/your-first-change-to-nornir.md), troubleshooting. |
