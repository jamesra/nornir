# Bump a Nornir package's version

Change one package's version number, keep the release bill of materials in step, and check them with
`verify_package_versions.py`.

Nornir has two kinds of version number. Don't treat them as one:

| Number | Kept in | Read by |
|---|---|---|
| Package version | Each package's `pyproject.toml` (`[project] version`); for `dm4`, `__version__` in `dm4/dm4/__init__.py` | `pip` and `importlib.metadata` (Pyre's About box), the Pyre installer's file name |
| Release version | `VERSION` in the umbrella root | Image tags (`prod-<VERSION>`), image labels, the version on nornir.github.io |

`release/package-versions.yaml` (the bill of materials) copies each package version. Its entries marked
`docker: true` are written into every image's `org.nornir.package_versions.json.base64` label, so an image records
which package versions it holds. Packages without an entry in the file are not checked.

Bumping `VERSION` for an image release is step 2 of [Release Nornir images](release-nornir-images.md); this page is
the package part. Committing and pushing follow [Ship a Nornir change across submodules](ship-a-nornir-change-across-submodules.md).

## Steps

Run these from the umbrella root, with each package on its branch.

1. **Set the new version in the package.** Edit the `version = "..."` line in `<package>/pyproject.toml`, e.g.
   `nornir-imageregistration/pyproject.toml`. For `dm4`, edit `__version__` in `dm4/dm4/__init__.py`. Change
   nothing else: `nornir-pyre/setup.py` and the Pyre installer script read `pyproject.toml`.

2. **Set the same version in the bill of materials.** In `release/package-versions.yaml`, change that package's
   `version:` to the same string, in quotes:

   ```yaml
   nornir_imageregistration:
     path: nornir-imageregistration
     version: "1.6.7"
     docker: true
   ```

3. **Check that they agree.** The script needs PyYAML and Python 3.11 or newer:

   ```bash
   python -m pip install pyyaml
   python release/verify_package_versions.py
   ```

   % check: skip-inline build-freeze.ps1 is in nornir-pyre, which the checker does not search
   It prints `verify_package_versions: OK`. CI runs the same check: the umbrella's `Unit tests` workflow (step
   `Verify package versions`) turns red on a mismatch when you push the umbrella, and the Pyre installer build (`build-freeze.ps1`
   and the `Pyre Windows Release` workflow) fails on one too. Run it yourself first so the push stays green.

4. **Commit the package, then the umbrella.** Commit `pyproject.toml` inside the package. Then commit
   `release/package-versions.yaml` together with the package's pointer in the umbrella:

   ```bash
   git -C nornir-imageregistration commit -m "Version 1.6.7" -- pyproject.toml
   git add nornir-imageregistration
   git commit -m "Update nornir-imageregistration: version 1.6.7" -- nornir-imageregistration release/package-versions.yaml
   ```

   Push in the order in [Ship a Nornir change across submodules](ship-a-nornir-change-across-submodules.md),
   steps 3 to 6.

5. **Refresh installed copies.** An editable install reports the version it had when it was installed. Re-run
   `python -m pip install -e <package>` where you need `pip show` or Pyre's About box to show the new number; the
   [Nornir programmer shell](nornir-programmer-shell.md) does this when it starts.

The images record the new version only when they are built again, with a new `VERSION`:
[Release Nornir images](release-nornir-images.md).

## Pyre's version moves by itself

% check: skip-inline build-freeze.ps1 and build-installer.ps1 are in nornir-pyre, which the checker does not search
Don't bump Pyre's patch number by hand for a local installer build. `release/bump_pyre_version.py` moves
`nornir-pyre/pyproject.toml`, Pyre's entry in `release/package-versions.yaml` and `nornir-pyre/pyre/CHANGELOG.user.md`
to the next patch: `build-installer.ps1` runs it after each successful build, and `build-freeze.ps1` runs it before a
build when the current version has already shipped. Commit
those three files afterwards, as in step 4. A minor or major Pyre version you still set by hand (steps 1 to 4).

## Troubleshooting

| Message | Cause | Fix |
|---|---|---|
| `verify_package_versions: FAILED` then `nornir_shared: BOM says '1.5.3' but tree has '1.5.4'` | Step 1 or step 2 was skipped for that package. | Make the YAML match `pyproject.toml` (step 2). |
| `Install PyYAML: pip install pyyaml` | PyYAML is missing from the Python you ran. | `python -m pip install pyyaml`. |
| `ModuleNotFoundError: No module named 'tomllib'` | Python older than 3.11. | Use the Python 3.13 environment the packages need, e.g. in the [Nornir programmer shell](nornir-programmer-shell.md). |
| `<package>: failed to read tree: No static project.version in ...` | `pyproject.toml` has no literal `version =` line (for example `dynamic = ["version"]`). | Put the version back as a literal string. |
| `<package>: failed to read tree: [Errno 2] No such file or directory` | The package's submodule is not checked out. | `git submodule update --init <path>`. |
| `pip show` still prints the old version | The editable install predates the bump. | Step 5. |
