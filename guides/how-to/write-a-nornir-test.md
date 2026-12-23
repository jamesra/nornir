# Write a Nornir test

Add a test to a Nornir package: pick the style and base class, give it inputs, mark it, run it, and add it to the
list CI runs.

How to run the existing suites, the test-data variables and how to read a failure are in
[Run the Nornir test suites](run-the-nornir-test-suites.md). Tests for a new pipeline stage (a tiny volume run through
`Pipelines.xml`) are in [Write a Nornir pipeline stage](write-a-nornir-pipeline-stage.md), step 4.

A Nornir test guards a number a scientist will rely on: where a tile lands, how far a section moved, which pixel value
was kept. Test the value, with a tolerance you can justify, not only that the code ran.

## 1. Put the file where the umbrella run finds it

| Package | Folder | Import the code as |
|---|---|---|
| `nornir-imageregistration` | `nornir-imageregistration/tests/` (subfolders such as `transforms/`, `spatial/`) | `import nornir_imageregistration` |
| `nornir-buildmanager` | `nornir-buildmanager/tests/` (`operations/`, `pipeline/`, `importers/`, ...) | `from nornir_buildmanager.operations import ...` |
| `nornir-shared`, `nornir-pools` | `<package>/tests/` | `import nornir_shared`, `import nornir_pools` |

Name the file `test_<what it checks>.py`. The umbrella `pytest.ini` collects these folders and puts
`nornir-imageregistration/tests` on the import path, so `import setup_imagetest` works from any package.

Two rules from CI:

- **Start the file with `from __future__ import annotations`.** CI runs Python 3.13; the programmer shell runs 3.14,
  which defers annotations. A type hint that names a class defined later in the file passes locally and fails in CI
  with `NameError`.
- **Don't import a helper from another test file by module name.** Several packages have a top-level `tests` package,
  and `--import-mode=importlib` keeps only the first one. Load a shared helper by its path with
  `importlib.util.spec_from_file_location`, as `test_stos_warp_histogram_degrees.py` does.

## 2. Choose the style

| The test needs | Use |
|---|---|
| Only data it makes itself (arrays, a tiny volume) | A plain pytest function with `tmp_path`. pytest deletes the folder later. Most new tests look like this. |
| Its output kept for you to look at (images, `.mosaic`, `.stos`) | A class derived from `TestBase` in `setup_imagetest.py`. It writes to `$TESTOUTPUTPATH/<Class>/<test>/`, empties that folder at the start of the test, and leaves it after. |
| Files from the test corpus (`TESTINPUTPATH`) | `ImageTestBase` (inputs under `Images/`) or `TransformTestBase` (inputs under `Transforms/<TestName>/`, tiles under `Transforms/mosaics/`), and the `needs_data` marker. |
| The large repro corpus (`INPUT_NORNIR_DATA`) | `setup_imagetest.input_nornir_join(...)`. Keep such tests out of the CI lists. |

`TestBase` also closes the process pools after each test (it fails the test if they take over 120 s) and writes a
cProfile file next to the output when `PROFILE` is set.

`nornir-buildmanager/tests/testbase.py` has an older `TestBase` with the same name: it writes one output folder per
**class** (`$TESTOUTPUTPATH/<Class>/`), not per test. Use the `setup_imagetest` one for new tests.

### Inputs

- Make small inputs in the test when you can (the `image_pair` fixture in `test_stos_brute_all.py` rotates and shifts
  one image to get a pair with a known answer).
- When the test needs real tissue, add a **small** real file to the corpus under `Images/`, `PlatformRaw/`,
  `Transforms/` or `VolumeMetaData/` (folders: Nornir's `TEST_DATA_SETUP.md`). Never read a volume on the NAS from a
  test.
- The conftest in `nornir-imageregistration` reseeds Nornir's random padding noise before every test, so a test gives
  the same result alone and in a suite. Seed your own random data too (`np.random.default_rng(0)`).

### The CPU/GPU backend

Nornir picks CuPy when it can. A test that must give the same answer everywhere pins the backend with a fixture and
puts the old one back:

% check: skip excerpt; needs a Nornir checkout
```python
@pytest.fixture
def numpy_backend():
    previous = nornir_imageregistration.GetActiveComputationLib()
    nornir_imageregistration.SetActiveComputationLib(nornir_imageregistration.ComputationLib.numpy)
    yield
    nornir_imageregistration.SetActiveComputationLib(previous)
```

A test that needs the GPU uses the `cupy_backend` fixture of `test_stos_brute_all.py` (it skips when the CuPy probe
fails) and the `gpu` marker. GPU parity checks: [Profile and debug GPU stages](profile-and-debug-gpu-stages.md).

## 3. Mark it

Add a marker when the test needs something a routine run doesn't have:

| Marker | When |
|---|---|
| `@pytest.mark.needs_data` | It reads `TESTINPUTPATH`. |
| `@pytest.mark.gpu` | It needs a real CUDA device. |
| `@pytest.mark.slow` | You **measured** it far over a routine run's time. |
| `@pytest.mark.graphical` | It needs PyQt6, OpenGL or a display. |

A marker not declared in `pytest.ini` filters nothing; add a new one there first.

## 4. Example

This file checks that a rigid transform maps section points to the target and back, and that a saved 8-bit tile
reads back with the same pixel values. Saved as `nornir-imageregistration/tests/test_docs_example.py`:

% check: skip needs a Nornir checkout and its test helpers
```python
from __future__ import annotations

import os

import numpy as np
import pytest

import nornir_imageregistration
import setup_imagetest


@pytest.fixture
def numpy_backend():
    """Run on NumPy and restore the previous backend afterwards."""
    previous = nornir_imageregistration.GetActiveComputationLib()
    nornir_imageregistration.SetActiveComputationLib(nornir_imageregistration.ComputationLib.numpy)
    yield
    nornir_imageregistration.SetActiveComputationLib(previous)


@pytest.mark.parametrize('angle_degrees', [0.0, 5.0, -90.0])
def test_rigid_round_trip(numpy_backend, angle_degrees: float) -> None:
    """Points mapped to the target and back land where they started."""
    transform = nornir_imageregistration.transforms.Rigid(target_offset=(500, 1000),
                                                          source_rotation_center=(150, 300),
                                                          angle=np.radians(angle_degrees))
    points = np.array([[0, 0], [150, 300], [999, 999]], dtype=np.float64)

    back = transform.InverseTransform(transform.Transform(points))

    np.testing.assert_allclose(back, points, atol=1e-6)


class TestSaveTile(setup_imagetest.TestBase):
    """TestBase gives each test its own output folder under TESTOUTPUTPATH."""

    def test_uint8_tile_reads_back_unchanged(self) -> None:
        rng = np.random.default_rng(0)
        tile = rng.integers(0, 256, size=(64, 96), dtype=np.uint8)
        path = os.path.join(self.TestOutputPath, 'tile.png')

        nornir_imageregistration.SaveImage(path, tile)
        loaded = nornir_imageregistration.LoadImage(path, dtype=np.uint8, backend='numpy')

        self.assertEqual(loaded.shape, tile.shape)
        np.testing.assert_array_equal(loaded, tile)
```

Run it from `/workspace` in the [Nornir programmer shell](nornir-programmer-shell.md):

```bash
python -m pytest -q nornir-imageregistration/tests/test_docs_example.py
```

It prints `4 passed` (three angles and the tile), and the tile is in
`$TESTOUTPUTPATH/TestSaveTile/test_uint8_tile_reads_back_unchanged/tile.png`.

## 5. Show that it catches the bug

A test for a fix must **fail on the code before the fix**. Run it there first, without touching your checkout:

1. Copy the committed tree of the umbrella and each package with `git archive HEAD` into a scratch folder (as in
   [Run the Nornir test suites](run-the-nornir-test-suites.md), Less common, "A throwaway copy").
2. Put only your new test file into that copy.
3. Run it in a throwaway container on the copy. From PowerShell, with `$S` the scratch folder:

   ```powershell
   docker run --rm -v "${S}\tree:/workspace" -v "${S}\out:/tmp/nornir-test-output" -e TESTOUTPUTPATH=/tmp/nornir-test-output -e NORNIR_COMPUTATIONAL_LIBRARY=numpy -w /workspace nornir:dev-cursor-base bash -c 'bash /usr/local/bin/install-monorepo-editables.sh > /dev/null && python -m pytest -p no:cacheprovider -q nornir-imageregistration/tests/test_<name>.py'
   ```

4. It must fail there, and pass on your fixed checkout. Say both results in the commit message.

Leave out `NORNIR_COMPUTATIONAL_LIBRARY=numpy` and add `--gpus all` when the test is about the GPU path and the GPU is
free ([Profile and debug GPU stages](profile-and-debug-gpu-stages.md), "Before you start").

## 6. Add it to the CI list

CI does not discover tests: the umbrella's `.github/workflows/unit-tests.yml` names each file. `nornir-shared`,
`nornir-imageregistration`, `nornir-buildmanager` and `nornir-pyre` also list their tests in their own
`.github/workflows/python-app.yml`; add the file there too ([Ship a Nornir change across
submodules](ship-a-nornir-change-across-submodules.md)). `nornir-pools` runs its whole `tests/` folder.

| Your test | Add its file to |
|---|---|
| Needs no test data, no GPU, no display | The `Run A-class unit tests` step. |
| Needs only images or transforms that are in the small `ci-testdata-v1` pack | The `Run B-class unit tests` step. CI downloads the pack from the `nornir-imageregistration` release `ci-testdata-v1`; the run fails if it can't. |
| Needs the full corpus, the repro corpus, a GPU or a display | Neither list. It runs in the programmer shell only. |

Then:

1. Run the A-class list with an empty `TESTINPUTPATH`, as CI does
   ([Run the Nornir test suites](run-the-nornir-test-suites.md), step 3).
2. Commit the test in the package's repository, then the workflow change and the submodule pointer in the umbrella
   ([Build and test the tools from source](https://github.com/jamesra/Viking/blob/dev/guides/how-to/build-and-test-from-source.md)).
3. After the push, check that the `Unit tests` run for the umbrella is green: `gh run list --repo jamesra/nornir --limit 3`.

## Troubleshooting

| Message | Cause | Fix |
|---|---|---|
| `NameError: name '<Class>' is not defined` in CI only | Python 3.13 evaluates the annotation at import. | `from __future__ import annotations` at the top of the file. |
| `EnvironmentError: TESTOUTPUTPATH environment variable should specify output data directory` | A `TestBase` test ran without `TESTOUTPUTPATH`. | Set it ([Run the Nornir test suites](run-the-nornir-test-suites.md), step 2). |
| `SKIPPED ... needs_data: TESTINPUTPATH is not set` (or `... does not exist`, `... holds no test data`, `test input ... is missing or empty`) | A `TestBase`-derived test that reads the corpus ran without it. | Point `TESTINPUTPATH` at the corpus, and mark the test `needs_data` so `-m "not needs_data"` deselects it. |
| `PytestUnknownMarkWarning: Unknown pytest.mark.<name>` | The marker is not declared in `pytest.ini`, so `-m` does not filter on it. | Use one of the four markers, or declare the new one. |
| `ClosePools timed out during tearDown` | The test left a pool task running. | Wait for every task you queue before the test ends. |
| Passes alone, fails in the suite | Shared state: a backend left on CuPy, a module global, unseeded random data. | Restore what you change in a fixture's teardown; seed your data. |
