# Nornir test data setup

Tests read input from an external corpus and write output outside the repo. Both are set by
environment variables. The umbrella `pytest.ini` collects every package's tests from the repo root.

## Environment variables

| Variable | Windows host | Dev container (`cursor-dev`) | CI (`unit-tests.yml`) |
|----------|--------------|------------------------------|-----------------------|
| `TESTINPUTPATH` | `D:\nornir-testdata` | `/nornir-testdata` (read-only mount) | `${{ github.workspace }}/testdata` |
| `TESTOUTPUTPATH` | `C:\Temp\Nornir` | `/tmp/nornir-test-output` | `${{ github.workspace }}/testdata_output` |

The dev container sets both (`nornir-docker/compose.cursor-dev.yaml`). On the host, set them yourself.
Test output never goes in the repo tree.

`NORNIR_HEADLESS=1` keeps matplotlib off-screen (`Agg`). `nornir-imageregistration/conftest.py`
defaults it; set it explicitly for other runs (skill `nornir-headless-unit-tests`).

## The test corpus

- Download: http://rogue1.codepharm.net/nornir-testdata.zip (about 24 GB), unzip, point
  `TESTINPUTPATH` at the folder.
- Main folders: `Images/`, `PlatformRaw/`, `Transforms/`, `VolumeMetaData/`, `refine_fixtures/`.
- `PlatformRaw/MRC/` (added 2026-10-29, about 1 GB): two raw SerialEM sections of SmallMouse and a few
  outputs of its 2014 build, used by `nornir-buildmanager/tests/importers/test_mrc_smallmouse.py`
  (skips when absent). Not yet in the zip; copy from `D:\nornir-testdata\PlatformRaw\MRC` or the NAS.
- `PlatformRaw/IDOC/RC2_4Square/`: each section's `.idoc` lists all 813 captured tiles, but only 4 tile images are
  on disk, so every import logs a RemoveMissingTiles ERROR for the other 809. That is expected here; tests
  count on the full idocs, so don't trim them.
- Importing from the corpus writes the idoc parse cache (`*.idoc.pickle`, `*.log.pickle`) beside each `.idoc`.
  Set `NORNIR_IMPORT_CACHE_PATH` to a scratch folder to keep it out of the corpus.

Tests built on `nornir-imageregistration/tests/setup_imagetest.py` skip with a `needs_data:` reason
when `TESTINPUTPATH` is unset, missing or empty, or when one input file is missing.

## Running tests

From the repo root, Windows host:

```powershell
$env:TESTINPUTPATH = 'D:\nornir-testdata'
$env:TESTOUTPUTPATH = 'C:\Temp\Nornir'
$env:NORNIR_HEADLESS = '1'
venv\pyre314\Scripts\pytest.exe                                   # everything in pytest.ini testpaths
venv\pyre314\Scripts\pytest.exe -m "not graphical and not slow and not gpu and not needs_data"
venv\pyre314\Scripts\pytest.exe nornir-imageregistration/tests/test_tiles.py
```

Dev container: `/opt/venv/bin/python -m pytest ...` from `/workspace` (variables already set).

Markers declared in `pytest.ini` (deselect with `-m "not <marker>"`):

| Marker | Meaning |
|--------|---------|
| `needs_data` | needs the `TESTINPUTPATH` corpus |
| `gpu` | needs a real CUDA device, not just an importable CuPy |
| `graphical` | needs PyQt/OpenGL/a display |
| `slow` | measured to take far longer than a routine verification run |

Only tests that carry a marker are deselected; most corpus tests skip at run time instead (above).
Known flaky and baseline failures, and the lint/type delta check: skill `nornir-verify-change`.

## CI fixture pack (`ci-testdata-v1`)

CI does not download the full corpus. `.github/workflows/unit-tests.yml` runs two groups:

- **A-class** tests with an empty `TESTINPUTPATH`.
- **B-class** tests after it stages the `ci-testdata-v1` pack (a small subset of `Images/` and
  `Transforms/`, budget 200 MB) into `TESTINPUTPATH`. The pack is the release asset
  `ci-testdata-v1.zip` on `jamesra/nornir-imageregistration`, cached by key `ci-testdata-v1`. A missing
  pack fails the job.

To add a B-class test's inputs, add them to the selection lists in
`nornir-imageregistration/tests/fixtures/build_ci_testdata.py`, then rebuild the pack from a full corpus:

```powershell
cd nornir-imageregistration
..\venv\pyre314\Scripts\python.exe tests\fixtures\build_ci_testdata.py --testinput D:\nornir-testdata --out ci-testdata-v2.zip
```

Upload it as a new release (`ci-testdata-v2`) on `jamesra/nornir-imageregistration` and change the tag
and cache key in `unit-tests.yml` to match (the script's docstring has the `gh release create` command).
