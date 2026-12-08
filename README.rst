Nornir
======

Umbrella project for all nornir packages.

**Full documentation and API reference:** https://nornir.github.io/

**Developer overview:** `docs/developer_notes.rst`_ (also published under *Developer notes* on the doc site).


.. _docs/developer_notes.rst: docs/developer_notes.rst


Clone
-----

::

    git lfs install
    git clone --recurse-submodules -b dev https://github.com/jamesra/nornir.git
    cd nornir
    git lfs pull

``git lfs install`` runs once per machine. The Pyre installer under ``docs/_static/downloads`` is stored with Git LFS; without ``git lfs pull`` git lists it as modified.
