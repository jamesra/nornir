# Ship a Nornir change across submodules

Commit a change that touches one or more Nornir packages, record it in the umbrella, push in an order that keeps every
CI run honest, and check the runs.

Every `nornir-*` package (and `dm4`) is its own GitHub repository and a git submodule of the umbrella
[nornir](https://github.com/jamesra/nornir) repository. A commit inside a package is invisible to the umbrella, to
other clones and to the Docker images until the umbrella records the new commit (the **pointer**). The pointer is
part of the change, not a follow-up.

Cloning and first-time setup are in [Build and test the tools from source](https://github.com/jamesra/Viking/blob/dev/guides/how-to/build-and-test-from-source.md); a change
that also touches Viking, `gRPC_Protos` or Sam2Trainer follows
[Make a change that spans repositories](https://github.com/jamesra/Viking/blob/dev/guides/how-to/make-a-cross-repo-change.md) as well.

## Branches and CI per repository

Each submodule's branch is the `branch =` line in the umbrella's `.gitmodules`. Commit and push on that branch.

| Repository (path in the umbrella) | Branch | Its own CI |
|---|---|---|
| umbrella (`.`) | `dev` | `Unit tests`, `Documentation`, `Pyre Windows Release` (below) |
| `nornir-shared` | `dev` | `Python application`: Ubuntu, macOS, Windows |
| `dm4` | `master` | none |
| `nornir-pools` | `master` | `Python application`: Ubuntu, macOS, Windows |
| `nornir-imageregistration` | `dev` | `Python application`: Ubuntu, macOS, Windows |
| `nornir-volumemodel` | `master` | none |
| `nornir-volumecontroller` | `master` | none |
| `nornir-web` | `master` | none |
| `nornir-buildmanager` | `dev` | `Python application`: Ubuntu, macOS, Windows |
| `nornir-pyre` | `dev` | `Python application`: Ubuntu only, headless Qt |
| `nornir-builddashboard` | `main` | none |
| `nornir-docker` | `main` | none |

The two kinds of run test different things:

| Workflow | Runs on | Tests the code from |
|---|---|---|
| Package `Python application` | A push to that package's branch | That package's commit, plus its Nornir dependencies **installed from the tip of their GitHub branch** (`nornir-shared@dev`, `nornir-pools@master`, `nornir-imageregistration@dev`, `dm4@master`) |
| Umbrella `Unit tests` | A push to the umbrella's `dev` (and `main`, `master`) | Every package at the commit the umbrella's **pointers** record |
| Umbrella `Documentation` | A push to `master` or `main` only (not `dev`) that touches `docs/`, `VERSION` or a package | The pointers; publishes nornir.github.io |
| Umbrella `Pyre Windows Release` | A pushed `pyre-*` or `v*` tag | The pointers; see [Release Nornir images](release-nornir-images.md) |

No workflow builds a Docker image; images follow [Release Nornir images](release-nornir-images.md).

## Steps

Run these from the umbrella root. Examples change `nornir-imageregistration` and `nornir-buildmanager`.

1. **Check where each checkout stands.** A fresh clone leaves submodules detached; a commit on a detached `HEAD` is
   easy to lose. Each package must be on its branch:

   ```bash
   git submodule foreach -q 'echo "$name: $(git rev-parse --abbrev-ref HEAD), $(git status --porcelain | wc -l) changed"'
   git submodule status
   ```

   `HEAD` in the first output means detached: `git -C <package> switch <branch>` before you commit. A `+` in front of a
   line in `git submodule status` means that package's checkout differs from the recorded pointer.

2. **Commit inside each package**, dependencies first, naming only your own paths:

   ```bash
   git -C nornir-imageregistration commit -m "<what and why>" -- <paths you changed>
   git -C nornir-buildmanager commit -m "<what and why>" -- <paths you changed>
   ```

   A new test file goes in the package's own `Python application` list and in the umbrella's `Unit tests` list
   ([Write a Nornir test](write-a-nornir-test.md), step 6).

3. **Push each package, dependencies first.** The package CI installs the other packages from their GitHub branch
   tips, so push a package before the packages that import it. Otherwise their run tests your new code against the
   old dependency and fails (or passes) for the wrong reason. The order:

   1. `nornir-shared`
   2. `dm4`
   3. `nornir-pools`
   4. `nornir-imageregistration`
   5. `nornir-volumemodel`, then `nornir-volumecontroller`, `nornir-web`
   6. `nornir-buildmanager`
   7. `nornir-pyre`
   8. `nornir-builddashboard`, `nornir-docker`

   ```bash
   git -C nornir-imageregistration push origin dev
   git -C nornir-buildmanager push origin dev
   ```

4. **Record the pointers in the umbrella**, in one commit that names the packages and the reason:

   ```bash
   git add nornir-imageregistration nornir-buildmanager
   git commit -m "Update nornir-imageregistration, nornir-buildmanager: <why>" -- nornir-imageregistration nornir-buildmanager
   ```

   Add only the pointers you moved. `git submodule status` now shows no `+` on those lines.

5. **Push the umbrella last**, with the check that every recorded commit is on GitHub:

   ```bash
   git push --recurse-submodules=check origin dev
   ```

   Git refuses the push if a pointer names a commit no remote has. The umbrella's `Unit tests` would otherwise fail at
   checkout.

6. **Check the runs** in every repository you pushed that has CI, and in the umbrella:

   ```bash
   gh run list --repo jamesra/nornir-imageregistration --limit 3
   gh run list --repo jamesra/nornir-buildmanager --limit 3
   gh run list --repo jamesra/nornir --limit 3
   ```

   Open a failure with `gh run view <id> --log-failed`. What a failing test line means is in
   [Run the Nornir test suites](run-the-nornir-test-suites.md), step 4.

The umbrella's B-class list needs the small CI fixture pack, the `ci-testdata-v1` release of
`nornir-imageregistration`; the run fails if it can't download it. Adding a file to that pack:
[Add a file to the Nornir test corpus](add-a-file-to-the-nornir-test-corpus.md).

To get the change on another machine: `git pull`, then `git submodule update --init`.

## Troubleshooting

| Message | Cause | Fix |
|---|---|---|
| `The following submodule paths contain changes that can not be found on any remote:` | `git push --recurse-submodules=check` found a pointer to an unpushed package commit. | Push that package (step 3), then the umbrella again. |
| `upload-pack: not our ref` in the umbrella's `Unit tests` checkout step | The umbrella was pushed with a pointer to a commit that is not on GitHub. | Push the package; re-run the workflow with `gh run rerun <id>`. |
| `! [rejected] dev -> dev (fetch first)` | Someone pushed to that repository since you fetched. | `git -C <package> fetch`, look at `git -C <package> log --oneline HEAD..@{u}`, then merge or rebase your commits on top. |
| `+` in `git submodule status` after a container recreate, and your commits seem gone | The checkout was reset to the recorded pointer; your commits are still on the branch. | `git -C <package> switch <branch>`, then bump the pointer (step 4). |
| `fatal: could not read Username for 'https://github.com'` | You pushed from inside the programmer shell, which holds no GitHub credentials. | Commit inside the container; push from the host. |
| A package's CI fails on an import or a missing function that exists in your checkout | A dependency was pushed after the package that needs it, so CI installed the old tip. | Push the dependency, then `gh run rerun <id>` the failed run. |
