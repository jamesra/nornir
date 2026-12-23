# Release Nornir images

Cut a Nornir release: bump the version, build the `prod` and `cupy` images from a clean clone, publish them, and
refresh the developer images when their base changes.

For maintainers, on the dev box, in PowerShell 7. You need `docker login ghcr.io` with a token that can write packages
([Accounts and tokens](https://github.com/jamesra/connectomes-deploy/blob/main/guides/how-to/accounts-and-tokens.md)). Pushing and pinning the tags is in
[Publish and pin a release image set](https://github.com/jamesra/connectomes-deploy/blob/main/guides/how-to/publish-and-pin-a-release-image-set.md); this page is the Nornir part before
and around it. The image catalogue and build options are on the Nornir site:
[Image catalogue](https://nornir.github.io/docker/images.html).

## What publishes what

No CI workflow builds or pushes a Docker image. You build and push them by hand.

| Output | Made by | Started by |
|---|---|---|
| `ghcr.io/jamesra/nornir:prod`, `:cupy` and `:prod-<VERSION>`, `:cupy-<VERSION>` | `docker-build.ps1`, `docker-push.ps1` | You, for every release |
| `:dev`, `:dev-cursor-base`, `:cursor-worker` (and `-<VERSION>` tags) | The same scripts | You, only when the developer image changes (below) |
| Pyre Windows installer, GitHub Release `pyre-<version>` | `pyre-windows-release.yml` | Pushing a `pyre-*` **or `v*`** git tag, or running the workflow by hand |
| nornir.github.io | `docs.yml` | A push to `master` that touches `docs/`, `VERSION` or a package |
| Nothing (checks only: package versions against `release/package-versions.yaml`, then the tests) | `unit-tests.yml` | Every push to `dev` or `master` |

Two version ids exist: the root `VERSION` file names the release and the image tags; each package's `pyproject.toml`
holds that package's own version (Pyre's installer uses Pyre's). A Nornir release gets no git tag; the `Release <VERSION>` commit and the image tags record it. **Don't push a
`v<VERSION>` tag:** a `v*` or `pyre-*` tag starts `pyre-windows-release.yml`, the separate Pyre installer release.

## Cut a release

1. **Push the code.** Commit and push inside each changed package first, then the umbrella's submodule pointer
   ([Build and test the tools from source](https://github.com/jamesra/Viking/blob/dev/guides/how-to/build-and-test-from-source.md)). Wait for the `Unit tests` run to pass:

   ```bash
   gh run list --repo jamesra/nornir --limit 3
   ```

2. **Bump `VERSION`.** Every publish needs a new `VERSION`: `docker-push.ps1` refuses to move a versioned tag GHCR
   already holds. In the umbrella checkout, raise the last number in `VERSION`, then:

   ```bash
   python release/verify_package_versions.py
   ```

   Commit only `VERSION` as `Release <VERSION>` on `dev` and push. If a package's `pyproject.toml` changed, update
   `release/package-versions.yaml` to match in the same commit
   ([Bump a Nornir package's version](bump-a-nornir-packages-version.md)); the check above fails until they agree,
   and so does the `Unit tests` run the push starts.

3. **Clone clean.** The `prod` image copies whole package folders, so a stray file in a working checkout (another
   session's edit, a `build/` folder) would be published. In a new scratch folder:

   ```bash
   d=<scratch>/nornir-release
   git -c core.longpaths=true clone -q --branch dev https://github.com/jamesra/nornir $d
   git -C $d -c core.longpaths=true submodule update -q --init nornir-shared nornir-pools nornir-imageregistration dm4 nornir-buildmanager nornir-docker
   git -C $d status --porcelain --ignored
   git -C $d submodule foreach -q 'git status --porcelain --ignored'
   ```

   Both status commands must print nothing. Use a fresh clone for each release.

4. **Build `prod` and `cupy`** from the clone, in PowerShell:

   ```powershell
   .\nornir-docker\docker-build.ps1 -Images prod,cupy
   ```

   It also tags `nornir:prod-<VERSION>` and `nornir:cupy-<VERSION>`. In the output, `revision=` must be the clone's
   `git rev-parse HEAD`. Only these two images hold the package code; the developer images mount it.

5. **Check the new code is inside.** Replace `<symbol>` and `<file>` with something your change added:

   ```powershell
   docker run --rm --entrypoint sh nornir:cupy -c "grep -c <symbol> /opt/nornir/nornir-imageregistration/nornir_imageregistration/<file>.py; ls -d /opt/nornir/*/build"
   ```

   The count must be 1 or more and `ls` must find no `build` folder.

6. **Push and pin** from the clone: [Publish and pin a release image set](https://github.com/jamesra/connectomes-deploy/blob/main/guides/how-to/publish-and-pin-a-release-image-set.md),
   steps 2 to 5, with `-Images prod,cupy`. The push refuses images whose labels are not this clone's `VERSION` and
   `HEAD`.

7. **Run it on the build hosts.** [Publish and pin a release image set](https://github.com/jamesra/connectomes-deploy/blob/main/guides/how-to/publish-and-pin-a-release-image-set.md),
   step 6 (Nornir build appliance), then check a host with [Run the build appliance](https://connectomes.pitt.edu/how-to/run-the-build-appliance.html).
   A running container keeps its old image until it is recreated.

8. **Fast-forward `master`** to the release commit, never by force. In the umbrella this also starts `docs.yml`,
   which publishes the Nornir site:

   ```bash
   git push origin <release-commit>:refs/heads/master
   ```

   Do the same in each package that has a `master` branch, pushing the commit the release records for it
   (`git -C $d submodule status` lists them): `git -C <package> push origin <commit>:refs/heads/master`. A push
   rejected as `non-fast-forward` means that `master` has commits of its own: stop and ask.

## Refresh the developer image (dev-cursor-base)

`nornir:dev-cursor-base` is the [Nornir programmer shell](nornir-programmer-shell.md)'s image and the base of the
[Cursor worker](run-the-cursor-worker.md). It holds Python, CuPy, pytest and the system tools, but not the Nornir
packages: they are installed from `/workspace` when a container starts. So a code change never needs a new
`dev-cursor-base`. Rebuild it when `nornir-docker/dev/Dockerfile`, `constraints-headless.txt`, the Python or CUDA
version, or `install-monorepo-editables.sh` changes.

1. Build it with the release labels, from a clean clone as in step 3:

   ```powershell
   .\nornir-docker\docker-build.ps1 -Images dev-cursor-base
   ```

   For the Cursor worker, `-Images cursor-worker` builds the base first, then the worker on it.

2. Run the A-class tests in it ([Run the Nornir test suites](run-the-nornir-test-suites.md), step 3).
3. Push it: `.\nornir-docker\docker-push.ps1 -Images dev-cursor-base` (add `cursor-worker` if you built it).
4. Others refresh with `.\nornir-docker\docker-pull.ps1 -Images dev-cursor-base`, then restart their shell.

`docker compose -f nornir-docker/compose.cursor-dev.yaml build cursor-dev` (and a Dev Containers rebuild) also builds
`nornir:dev-cursor-base`, but labels it version `0.0.0-dev` and revision `unknown`. That is fine for your own machine;
`docker-push.ps1` refuses to push it. Its default set (no `-Images`) includes the developer images, so always name the
images you push.

Check what you are about to push:

```powershell
docker image inspect nornir:dev-cursor-base --format '{{json .Config.Labels}}'
```

`org.opencontainers.image.revision` must be a commit, not `unknown`.

## Troubleshooting

| Message | Cause | Fix |
|---|---|---|
| `Not pushing anything: versioned tags are immutable` | `VERSION` was not bumped since the last push. | Step 2, then build again. |
| `Not pushing anything: these images are not labelled with this checkout's VERSION (<VERSION>) and a known revision` | The image was built by compose (revision `unknown`) or for another `VERSION`. | Build it with `docker-build.ps1` in the clone and push from there. |
| `Not pushing anything: these images were not built from this checkout (failed or partial build?)` | `prod` or `cupy` is left over from an older build, or you pushed from another checkout than you built in. | Build again in the clone (step 4) and push from the same clone. |
| `[nornir:<name>] up to date (sources, Dockerfile and build-args unchanged); skipping build.` | Nothing recorded has changed since the last build in this folder. | Expected. `-Force` builds anyway. |
| `Unknown image 'prod,cupy'` | `pwsh -File` passed the list as one string. | Run from a PowerShell prompt, or `pwsh -Command "& .\nornir-docker\docker-build.ps1 -Images prod,cupy"`. |
| `verify_package_versions.py` exits 1, or the `Unit tests` run fails at `Verify package versions` | A package's `pyproject.toml` and `release/package-versions.yaml` disagree. | Make the YAML match the package. |
| A Pyre installer release appeared that nobody asked for | A `v*` tag was pushed. | Push only `pyre-*` tags for Pyre; don't tag image releases. |
| Hosts still run the old code | Not pulled with `docker-pull.ps1` (which retags), or the container was not recreated. | [Publish and pin a release image set](https://github.com/jamesra/connectomes-deploy/blob/main/guides/how-to/publish-and-pin-a-release-image-set.md), step 6. |
