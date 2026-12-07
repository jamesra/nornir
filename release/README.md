# Nornir release metadata

## Files

- **[../VERSION](../VERSION)** — One line: the **monorepo release id** (e.g. `1.7.0`). It names the versioned image tags (`prod-<VERSION>`, `cupy-<VERSION>`); no git tag is pushed for it.
- **[package-versions.yaml](package-versions.yaml)** — Maps each **distribution** to the version shipped in that monorepo release, plus `path` and whether it is included in **headless Docker** images (`docker: true` / `false`).

## Release checklist

1. Bump versions in individual packages (`pyproject.toml` or `dm4/dm4/__init__.py`) as needed.
2. Update **[package-versions.yaml](package-versions.yaml)** so each `version` matches the tree.
3. Bump **[../VERSION](../VERSION)** for every image publish (versioned image tags are immutable).
4. Run **`python release/verify_package_versions.py`** from the repo root (requires **PyYAML**: `pip install pyyaml`).
5. Commit and push (submodules first, then the umbrella).
6. From a clean clone, build and push `prod` and `cupy`: `prod-<VERSION>`, `cupy-<VERSION>` and the floating `prod` / `cupy` tags. Steps: the **[docker-publish-ghcr](../.cursor/skills/docker-publish-ghcr/SKILL.md)** skill.
7. Fast-forward `master` to the released `dev` (umbrella and submodules; never force).

Do **not** push a `v<VERSION>` tag: any `v*` tag starts **Pyre Windows Release** (`.github/workflows/pyre-windows-release.yml`), which builds the Pyre installer from the tagged commit and publishes GitHub Release `pyre-<pyre-ver>` as latest.

**Pyre (Windows) installer release** — a separate, deliberate step: add a ``## <pyre-ver>`` section to ``nornir-pyre/pyre/CHANGELOG.user.md``, run ``python release/sync_pyre_user_changelog.py --write-docs``, then either:
   - push tag ``pyre-<pyre-ver>`` (a ``v*`` tag does the same), or
   - run VS Code task **pyre: build and publish Windows release** / ``release/publish_pyre_windows_release.ps1``, or
   - **workflow_dispatch** on **Pyre Windows Release**.
   Verify ``Pyre-Setup.exe`` on https://github.com/jamesra/nornir/releases/latest and the versioned asset on the ``pyre-*`` release.

## Pyre Windows installer

- **End-user docs:** `docs/packages/pyre_install.rst`
- **User changelog:** `nornir-pyre/pyre/CHANGELOG.user.md` → `docs/packages/pyre_changelog.rst` via `release/sync_pyre_user_changelog.py`
- **Developer / packaging:** `docs/development/pyre_development.rst`
- **Generate local constraints:** `python release/generate_pyre_windows_constraints.py` → `release/pyre-windows-constraints.txt` (machine-local paths; do not commit)
- **Build locally:** `nornir-pyre/packaging/windows/build-freeze.ps1`
- **Publish locally:** `release/publish_pyre_windows_release.ps1` (needs `gh` + built Setup.exe)
- **Latest download URL (docs):** `https://github.com/jamesra/nornir/releases/latest/download/Pyre-Setup.exe`

## Docker OCI labels

Image build passes `NORNIR_RELEASE` (from `VERSION`), `SOURCE_REVISION` (git SHA), `BUILD_DATE`, and **base64(minified JSON)** of docker-included package versions for `org.nornir.package_versions.json.base64`. Decode with base64 then parse JSON, or inspect all labels with `docker image inspect nornir:dev --format '{{json .Config.Labels}}'`.
