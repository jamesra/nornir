# Get commits out of a Nornir dev container

Move commits you made in the Nornir programmer shell to GitHub: the container has no GitHub credentials, so the push
runs on the host.

The [programmer shell](nornir-programmer-shell.md) has no push credentials. A `GITHUB_TOKEN` in its settings file
(the shipped example has none) is only for fetching private repositories: the start scripts hand it to each clone,
fetch, pull and submodule update they run, and never write it to a git config file. Use a read-only token. A push
from inside fails; run by an agent (no terminal) it says:

```text
fatal: could not read Username for 'https://github.com': No such device or address
```

In an interactive shell git asks for a username instead; GitHub does not accept a password there.

Keep it that way: commit wherever is convenient, push from Windows, where your GitHub login is. How the commits reach
Windows depends on the mode the shell runs in:

| You started the shell with | `/workspace` is | Your commits are |
|---|---|---|
| `D:\Docker\stack.ps1 nornir-dev shell` or `run-cursor-dev.ps1` (service `cursor-dev`) | Your Windows checkout, bind-mounted | Already in the Windows checkout. Go to [Mounted checkout](#mounted-checkout). |
| `run-cursor-dev.ps1 -Clone` (service `cursor-dev-clone`) | The `cursor-dev-work` Docker volume | Only in that volume. Go to [Clone in a volume](#clone-in-a-volume). |

Work only in a shell you started. Don't `docker exec` into, or reuse, a dev container someone else (or another agent
session) started: ask its owner to get their commits out.

(mounted-checkout)=
## Mounted checkout

1. **Commit on Windows if you can.** Edit and test in the container, then commit from a Windows shell; Git for
   Windows converts line endings the way the repositories expect.

2. **If you commit inside the container, set your name first.** Line endings are already handled: when `/workspace`
   is a Windows checkout mounted by Docker Desktop, the start script sets `core.autocrlf=true` in the container, as
   Git for Windows does on the host, so CRLF files don't show as changed. In the shell, once per start (`--rm`
   discards the settings on exit):

   ```bash
   git config --get core.autocrlf
   git config --global user.name "<your name>"
   git config --global user.email "<your GitHub email>"
   ```

   The first line should print `true`. If it prints nothing, run `git config --global core.autocrlf true`.

   Files stored with Git LFS (`docs/_static/downloads/*.exe`, such as `Pyre-1.7.7-Setup.exe`) still show as
   modified: the image has no `git-lfs`, so git in the container compares the installer with its LFS pointer. Leave
   them out of your commits.

   Then commit inside each package as on Windows, by path, e.g.
   `git -C /workspace/nornir-imageregistration commit -m "<what and why>" -- <paths you changed>`.

3. **Check the commits on Windows.** From the Nornir checkout in PowerShell, for each package you changed:

   ```powershell
   git -C nornir-imageregistration log --oneline origin/dev..HEAD
   git -C nornir-imageregistration show --stat HEAD
   ```

   A commit that changes far more lines than you edited is a line-ending rewrite: undo it with
   `git -C <package> reset --soft HEAD~1`, then stage it again on Windows.

4. **Push from Windows**, packages first, then the umbrella pointer:
   [Ship a Nornir change across submodules](ship-a-nornir-change-across-submodules.md), from step 3.

(clone-in-a-volume)=
## Clone in a volume

The `cursor-dev-work` volume outlives the container, but the next `-Clone` start is not a safe way back to it: the
start script checks out `NORNIR_CLONE_BRANCH` and pulls, then checks out the commits the umbrella records in every
package, which leaves commits on a package's detached `HEAD` unreferenced. `NORNIR_CLONE_REFRESH=1` deletes the
volume's contents, and every commit that is on no remote with it. Copy your commits out first, as git bundles.

When a `-Clone` start cannot fast-forward, the start script stops and says how much is at stake (here on `dev`):

```text
cursor-dev-entry: git pull --ff-only origin dev failed (local and remote branches differ).
cursor-dev-entry: unpushed commits in this clone: umbrella 1, submodules 2.
cursor-dev-entry: NORNIR_CLONE_REFRESH=1 re-clones by deleting /workspace, including every commit that exists only in this clone.
cursor-dev-entry: get those commits out first: nornir-docker-devcontainer skill, 'Rescue unpushed commits from the clone volume' (git bundle, then push from the host).
```

The steps below are that procedure from the Nornir `nornir-docker-devcontainer` skill
([`.cursor/skills/nornir-docker-devcontainer/SKILL.md`](https://github.com/jamesra/nornir/blob/dev/.cursor/skills/nornir-docker-devcontainer/SKILL.md)),
written for PowerShell on Windows.

1. **Write a bundle per repository** into `D:\nornir-test-output` from a throwaway container. It mounts the volume
   read-only and changes nothing, so it works whether or not your shell is still running; don't start another
   `-Clone` shell for this. In PowerShell 7:

   ```powershell
   docker run --rm --entrypoint bash -v nornir-docker_cursor-dev-work:/workspace:ro -v D:/nornir-test-output:/out nornir:dev-cursor-base -c 'git config --global safe.directory "*"; cd /workspace && git bundle create /out/umbrella.bundle HEAD --branches --not --remotes; git submodule foreach --quiet --recursive "git bundle create /out/\$(echo \$sm_path | tr / _).bundle HEAD --branches --not --remotes || true"'
   ```

   Each bundle holds the commits of one repository that are on no remote: `umbrella.bundle` for the umbrella, and
   one per package named after its folder (`nornir-imageregistration.bundle`). `fatal: Refusing to create empty
   bundle.` means that repository has nothing unpushed. The volume is named after the compose project;
   `docker volume ls` lists it.

2. **Bring the commits into your Windows checkout.** For each bundle, from the Nornir checkout (the umbrella is
   `.`):

   ```powershell
   git -C nornir-imageregistration fetch D:\nornir-test-output\nornir-imageregistration.bundle "refs/heads/*:refs/remotes/clone/*" "HEAD:refs/remotes/clone/HEAD"
   git -C nornir-imageregistration switch dev
   git -C nornir-imageregistration merge --ff-only clone/HEAD
   ```

   `clone/HEAD` is what was checked out in the volume; packages there sit on a detached `HEAD`, so their commits
   arrive only as `clone/HEAD`. Commits you made on a branch also arrive as `clone/<branch>`. Use each package's
   branch from `.gitmodules` in place of `dev` (table "Branches and CI per repository" in
   [Ship a Nornir change across submodules](ship-a-nornir-change-across-submodules.md)).

   `fatal: Not possible to fast-forward, aborting.` means the Windows branch has commits the bundle lacks: compare
   `git -C <package> log --oneline HEAD...clone/HEAD`, then rebase or cherry-pick as for any diverged branch.

3. **Check and push** as in steps 3 and 4 of [Mounted checkout](#mounted-checkout).

4. **Clean up.** Delete the bundles you made in `D:\nornir-test-output`, by name, and the `clone/*` refs in each
   repository, e.g. `git -C nornir-imageregistration update-ref -d refs/remotes/clone/HEAD`. Only now is
   `NORNIR_CLONE_REFRESH=1` safe.

## Troubleshooting

| Message | Cause | Fix |
|---|---|---|
| `fatal: could not read Username for 'https://github.com': No such device or address`, or a `Username for 'https://github.com':` prompt | A push from the container, which has no credentials. | Push from Windows (this page). |
| Every file shows ` M` in `git status` inside the container; `git diff --ignore-cr-at-eol --stat` shows nothing | No `core.autocrlf` in the container. | Mounted checkout, step 2. |
| `docs/_static/downloads/Pyre-1.7.7-Setup.exe` shows ` M` inside the container only | An LFS file; the image has no `git-lfs`. | Ignore it; don't commit it from the container. |
| `Author identity unknown` | No `user.name` or `user.email` in the container. | Mounted checkout, step 2. |
| `fatal: cannot change to '/workspace/<package>': No such file or directory` or `fatal: Need a repository to create a bundle.` | The path after `-C` is not a repository folder in `/workspace`. | `ls /workspace` and use the package's folder. |
| `cursor-dev-entry: git pull --ff-only origin <branch> failed (local and remote branches differ).`, then `unpushed commits in this clone: ...` | A `-Clone` start found local commits that diverge from the remote branch. | Don't set `NORNIR_CLONE_REFRESH=1` until the commits are out: [Clone in a volume](#clone-in-a-volume), from step 1. |
