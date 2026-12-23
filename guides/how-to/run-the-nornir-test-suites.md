# Run the Nornir test suites

Choose which Nornir tests to run, give them their test data, run the list CI runs, and read a failure.

Run the tests in the [Nornir programmer shell](nornir-programmer-shell.md): it sets the test-data paths and installs
your checkout. The first command for each package is in
[Build and test the tools from source](https://github.com/jamesra/Viking/blob/dev/guides/how-to/build-and-test-from-source.md); this page is the detail behind it.

## 1. Pick the tests with markers

Four markers are declared in the umbrella `pytest.ini`:

| Marker | The test needs | Deselect with |
|---|---|---|
| `graphical` | PyQt6, OpenGL or a display | `-m "not graphical"` |
| `slow` | far longer than a routine run (measured, not guessed) | `-m "not slow"` |
| `gpu` | a free CUDA device, not only an importable CuPy | `-m "not gpu"` |
| `needs_data` | the test-data folder (`TESTINPUTPATH`) | `-m "not needs_data"` |

The routine run in the programmer shell leaves all four out:

```bash
python -m pytest -m "not graphical and not slow and not gpu and not needs_data" -q
```

Run it from `/workspace` (the umbrella root): `pytest.ini` there sets the import paths and the packages to search.
Name a package folder, a file or one test (`<file>::<Class>::<test>`) to run less.

`gpu` is on the CuPy-only tests, and they also skip at run time when no CUDA device answers. `needs_data` is on the
tests measured to need the corpus, and the shared test bases skip with a `needs_data: ...` reason instead of failing
when `TESTINPUTPATH` is unset, missing or holds only empty folders. A corpus that is present but lacks one file still
fails. For a run that must pass without test data, use the CI list (step 3).

Pyre's Qt driver scripts (`*_qt.py` and a few others) are never collected when PyQt6 is missing; the programmer shell
has no PyQt6.

## 2. Give the tests their data

| Variable | In the programmer shell | Holds |
|---|---|---|
| `TESTINPUTPATH` | `/nornir-testdata`, read-only (from `NORNIR_TESTDATA_HOST`) | The test corpus: `Images/`, `PlatformRaw/`, `Transforms/`, `VolumeMetaData/`, `refine_fixtures/` |
| `TESTOUTPUTPATH` | `/tmp/nornir-test-output` (from `NORNIR_TESTOUTPUT_HOST`, `D:\nornir-test-output` by default) | Everything a test writes |
| `INPUT_NORNIR_DATA` | `/data`, read-only (from `NORNIR_REPRO_DATA_HOST`) | An optional large repro corpus a few diagnostic tests read |

Where to get the corpus, and its folders, is in Nornir's `TEST_DATA_SETUP.md` (in the checkout). Set
`NORNIR_TESTDATA_HOST` as in [Start the Nornir programmer shell](nornir-programmer-shell.md), step 2.

Outside the programmer shell, set both variables yourself, with the output outside the checkout:

```bash
export TESTINPUTPATH=$HOME/nornir-testdata
export TESTOUTPUTPATH=/tmp/nornir-test-output
mkdir -p "$TESTOUTPUTPATH"
```

A test built on the `TestBase` class of `nornir-imageregistration/tests/setup_imagetest.py` writes to
`$TESTOUTPUTPATH/<TestClass>/<test>/` and empties that folder when it starts. The output of the last run of each test
stays there for you to look at.

## 3. Run the list CI runs

The workflow `.github/workflows/unit-tests.yml` runs on every push to `dev`, on Python 3.13 (the programmer shell has
3.14), with `NORNIR_HEADLESS=1` and an **empty** `TESTINPUTPATH`. It first checks package versions against
`release/package-versions.yaml` ([Bump a Nornir package's version](bump-a-nornir-packages-version.md), step 3), then
runs two fixed lists of test files:

- **A-class:** files that pass with no test data. Run this list before you push a change to `nornir-shared`,
  `nornir-pools`, `nornir-imageregistration` or `nornir-buildmanager`.
- **B-class:** files that need the small `ci-testdata-v1` fixture pack. The workflow downloads it from the
  `ci-testdata-v1` release of `nornir-imageregistration`; a missing pack fails the run.

Run the A-class list in the programmer shell, read straight from the workflow so it stays current:

```bash
sed -n '/Run A-class unit tests/,/Run B-class/p' .github/workflows/unit-tests.yml \
  | tr -d '\r' | grep -oE 'nornir-[^ ]+' > /tmp/a-class.txt
xargs python -m pytest -q < /tmp/a-class.txt
```

To match CI exactly, point `TESTINPUTPATH` at an empty folder for this run:

```bash
mkdir -p /tmp/empty-testdata/Images /tmp/empty-testdata/Transforms
TESTINPUTPATH=/tmp/empty-testdata xargs python -m pytest -q < /tmp/a-class.txt
```

CI installs no CuPy, so every test runs on NumPy there. The programmer shell has CuPy. Started
without a GPU, Nornir finds no device and uses NumPy, and the GPU tests skip. Add
`NORNIR_COMPUTATIONAL_LIBRARY=numpy` in front of the command to run every test on NumPy, as CI does.

A new test that needs no data belongs in the A-class list: add its file to the workflow in the same commit.

## 4. Read a failure

pytest prints one block per failure, then a `short test summary info` list. Read the summary first, then the block of
the first failure only: later failures often follow from it.

| What you see | What it usually means |
|---|---|
| `SKIPPED ... needs_data: ...` (with `-rs`) | `TESTINPUTPATH` is unset, missing or empty (step 2). Not a failure. |
| `AssertionError: False is not true` on a line like `self.assertTrue(os.path.exists(ReferenceImagePath))` | The test-data file is missing: `TESTINPUTPATH` is wrong or an older corpus. Not a code fault. |
| `ERROR collecting <file>` and `Interrupted: 1 error during collection` | The file failed to import, so **no** test ran. Fix or `--ignore=<file>` it, then run again. |
| `FAILED` with a numeric assertion (`assert_allclose`, `Mismatched elements`) | A real result change. Look in `$TESTOUTPUTPATH/<TestClass>/<test>/` for the images the test wrote. |
| `LEAKED <n> child process(es) after pool shutdown` at the end, and exit code 1 though every test passed | A test left pool workers running (`nornir-imageregistration` check). They were killed. Find the test with `-x` and fix its pool shutdown. |

To stop at the first failure and look at the variables there, add `-x --pdb`
([Debug and profile Nornir Python](debug-and-profile-nornir-python.md)). Add `-rs` to list why each test was skipped.

## Troubleshooting

| Message | Cause | Fix |
|---|---|---|
| `cupy_backends.cuda.api.runtime.CUDARuntimeError: cudaErrorInsufficientDriver: CUDA driver version is insufficient for CUDA runtime version` in many ordinary tests (for example `test_stosgroup_workers.py`) | `NORNIR_COMPUTATIONAL_LIBRARY=cupy` is set, but the container has no GPU. | Set `NORNIR_COMPUTATIONAL_LIBRARY=numpy` for the run, or start the container with the GPU. |
| `Test exceeded 180s timeout: <test>` | A `nornir-pools` test ran over its per-test limit. | Usually a hung pool worker: run that test alone with `-x`. |
| `ClosePools timed out during tearDown` | A test's pool did not close within 120 s. | As above. |
| A test passes alone and fails in the full run | Shared state between tests. | Run the file alone, then with its neighbours, to find the pair. |

## Less common

- **Skip the leaked-worker check:** `NORNIR_ALLOW_LEAKED_WORKERS=1` (any value but blank or `0`) turns the check off
  entirely: leftover pool workers are neither reported nor killed.
- **The grid-refine fixture:** tests that need RC2 section 0690 under `PlatformRaw/IDOC/` skip when it is missing;
  `NORNIR_REQUIRE_GRID_REFINE_INPUT_SECTION=1` makes them fail instead.
- **Every test-harness variable** (these two and `NORNIR_VOLUME_METADATA_TIMINGS_VOLUME_PATH`), with its default:
  the Nornir
  [configuration reference](https://nornir.github.io/deployment/configuration_reference.html#runtime-tuning-environment-variables),
  table "Test harness variables".
- **GPU tests:** before you run them, check that the GPU is free; see
  [Profile and debug GPU stages](profile-and-debug-gpu-stages.md).
- **A throwaway copy:** to run tests without writing into a shared checkout (the editable install writes
  `*.egg-info`, Python writes `__pycache__`), copy the committed tree of the umbrella and each submodule with
  `git archive HEAD` into a scratch folder, mount it at `/workspace` in a `docker run --rm` of `nornir:dev-cursor-base`,
  run `bash /usr/local/bin/install-monorepo-editables.sh` and then pytest with `-p no:cacheprovider` (and
`NORNIR_COMPUTATIONAL_LIBRARY=numpy` if you leave out `--gpus all`). On a Windows bind mount this is slow: the A-class
list took about 20 minutes there, against under 2 minutes in CI.
