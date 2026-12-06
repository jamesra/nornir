Other repositories in the umbrella
====================================

These components are part of the same workspace. Their deep documentation lives in dedicated sections of this monodoc:

* **nornir-docker** — see :doc:`../docker/index`.
* **nornir-builddashboard** — MQTT build telemetry dashboard (sources submodule; Docker image/service name ``nornir-dashboard``). See `Watch builds on the dashboard <https://connectomes.pitt.edu/how-to/watch-builds-on-the-dashboard.html>`__.
* **nornir-pyre** — interactive registration and visualization (PyQt6 / OpenGL).

  * End users (Windows installer): |pyre-windows-installer-latest| — :doc:`pyre_install`
  * User changelog: :doc:`pyre_changelog`
  * Developers and packaging: :doc:`../development/pyre_development`

When a package gains stable public APIs worth autodoc, add a section under :doc:`index` and API stubs under ``docs/api/``.
