Release process
===============

This page covers how to cut a new Nornir monorepo release: bumping versions, updating the bill
of materials, and publishing OCI-labelled Docker images. A monorepo release pushes no git tag;
a Pyre installer release is a separate step (`Pyre Windows installer`_).

Source files
------------

``VERSION`` (monorepo root)
    Single line containing the current **monorepo release id** in semver form (e.g. ``1.7.0``).
    This file drives:

    - The Sphinx ``version`` / ``release`` fields used in this documentation.
    - The ``NORNIR_RELEASE`` build-arg passed to Docker images (``org.opencontainers.image.version``).
    - The versioned image tags pushed to GHCR (``prod-<VERSION>``, ``cupy-<VERSION>``, ...).
      Versioned tags are immutable, so every image publish needs a new ``VERSION``.

``release/package-versions.yaml``
    Bill of materials (BOM).  Maps each distribution name to the version shipped in the current
    monorepo release, plus the package's subdirectory and whether it is included in headless
    Docker images.  Example entry:

    .. code-block:: yaml

        packages:
          nornir_shared:
            version: "1.5.3"
            path: nornir-shared
            docker: true
          pyre:
            version: "1.5.2"
            path: nornir-pyre
            docker: false

``release/verify_package_versions.py``
    Reads ``package-versions.yaml``, reads each package's ``pyproject.toml`` (and ``dm4``'s
    ``__version__``), and exits non-zero on any mismatch.  Run from the repo root::

        pip install pyyaml   # one-time
        python release/verify_package_versions.py

Release checklist
-----------------

1. Bump individual package versions in their ``pyproject.toml`` files (or ``dm4/dm4/__init__.py``).
2. Update ``release/package-versions.yaml`` so every ``version`` matches the tree.
3. Bump ``VERSION`` (every image publish; ``docker-push.ps1`` refuses a versioned tag GHCR
   already has).
4. Run the verify script::

       python release/verify_package_versions.py

5. Commit and push all version changes (submodules first, then the umbrella).
6. From a clean clone, build ``prod`` and ``cupy`` and push them: ``prod-<VERSION>``,
   ``cupy-<VERSION>`` and the floating ``prod`` / ``cupy`` tags. The exact steps and checks are
   in the `docker-publish-ghcr skill
   <https://github.com/jamesra/nornir/blob/dev/.cursor/skills/docker-publish-ghcr/SKILL.md>`_.
7. Fast-forward ``master`` to the released ``dev`` (umbrella and submodules; never force).

Do not push a ``v<VERSION>`` git tag: a ``v*`` tag starts the Pyre installer release
(`Pyre Windows installer`_).

Docker images and OCI labels
-----------------------------

Build using ``nornir-docker/docker-build.ps1`` (PowerShell) or ``build.cmd`` (cmd) from the
``nornir-docker/`` directory.  These scripts read ``VERSION``, run ``git rev-parse HEAD``,
record the UTC build time, and embed a base64-encoded JSON BOM into the image as an OCI label.

Images declare the following `OCI annotations <https://github.com/opencontainers/image-spec/blob/main/annotations.md>`_:

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - Label key
     - Source
   * - ``org.opencontainers.image.version``
     - ``VERSION`` file
   * - ``org.opencontainers.image.revision``
     - ``git rev-parse HEAD``
   * - ``org.opencontainers.image.source``
     - Repository URL
   * - ``org.opencontainers.image.created``
     - UTC build time (RFC 3339)
   * - ``org.nornir.variant``
     - ``dev`` / ``prod`` / ``prod-cupy``
   * - ``org.nornir.package_versions.json.base64``
     - Base64-encoded JSON of docker-included packages

Inspect labels::

    docker image inspect nornir:dev --format '{{json .Config.Labels}}'

Decode the BOM (PowerShell)::

    $b64 = (docker image inspect nornir:dev --format '{{index .Config.Labels "org.nornir.package_versions.json.base64"}}')
    [System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($b64))

Sphinx documentation version
-----------------------------

The monodoc reads ``VERSION`` at build time (in ``docs/conf.py``) and sets the Sphinx
``version`` and ``release`` fields.  A single live site is published — there are no
separate versioned URL trees.  When you bump ``VERSION`` and the CI workflow runs, the
published documentation banner automatically reflects the new version.

.. seealso::

   :doc:`publishing_documentation` — how the docs CI workflow builds and deploys to ``nornir.github.io``.
   :doc:`../docker/images` — Docker image catalogue and build options.
   :doc:`pyre_development` — Pyre Windows installer build (PyInstaller + Inno Setup); CI workflow ``pyre-windows-release.yml`` runs on ``pyre-*`` / ``v*`` tags and ``workflow_dispatch``.

Pyre Windows installer
----------------------

Pyre ships a native Windows installer (``Pyre-<version>-Setup.exe``), not a Docker image.
Docs always link the **latest** build as |pyre-windows-installer-latest|
(:doc:`../packages/pyre_install`). Version history stays on ``pyre-*`` GitHub Releases.

A Pyre installer release is a separate, deliberate step, not part of a monorepo release. Start it
by pushing a ``pyre-<pyre-version>`` tag (preferred) or a ``v*`` tag, by ``workflow_dispatch``, or
locally with ``release/publish_pyre_windows_release.ps1``. Either tag starts
``.github/workflows/pyre-windows-release.yml`` on the tagged commit; it skips the build when that
``pyre-<version>`` release already has its installer.

Release automation:

1. Builds the frozen bundle and Inno Setup installer from ``nornir-pyre/pyproject.toml``.
2. Publishes GitHub Release ``pyre-<version>`` with both ``Pyre-<version>-Setup.exe`` and
   ``Pyre-Setup.exe``, marks it **latest**, and fills the release body from
   ``nornir-pyre/pyre/CHANGELOG.user.md``.
3. Regenerates :doc:`../packages/pyre_changelog` and triggers the Documentation workflow.

The installer filename and ``AppVersion`` come from ``nornir-pyre/pyproject.toml``
(via ``packaging/windows/build-installer.ps1``), not from the monorepo root ``VERSION``
file. Keep ``release/package-versions.yaml``'s ``pyre`` entry in sync with that
``pyproject.toml`` (``setup.py`` reads the same file and must not hardcode a version).

Maintainers: see the **Windows packaging and release** section in :doc:`pyre_development`.
End users: :doc:`../packages/pyre_install`.
