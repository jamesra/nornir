# Add a file to the Nornir test corpus

Give a Nornir test a small piece of real tissue data: choose where the file lives, shrink it, put it in every copy of
the corpus, and add it to the CI pack when CI must run the test.

How to write the test itself is in [Write a Nornir test](write-a-nornir-test.md); the test-data variables are in
[Run the Nornir test suites](run-the-nornir-test-suites.md), step 2.

A test on real tissue catches what a synthetic image cannot: TEM noise, folds, uneven brightness, real tile overlaps.
That is why Nornir keeps a corpus. It is also why the corpus must stay small and its files traceable: a reader of a
failing test has to know which volume and section the numbers came from.

## 1. Choose where the file lives

| The file is | Put it | The test finds it with |
|---|---|---|
| Up to a few MB, and the test must run everywhere, CI included | In the package, next to the tests: `<package>/tests/fixtures/<name>/`, with a `README.txt` | `os.path.join(os.path.dirname(__file__), 'fixtures', '<name>')` |
| Larger real data a test reads now and then | The corpus under `TESTINPUTPATH` (below) | `ImageTestBase`, `TransformTestBase` or `os.environ['TESTINPUTPATH']`, and the `needs_data` marker |
| A whole build's output, for a diagnostic run | Not the corpus: the repro corpus under `INPUT_NORNIR_DATA` | `setup_imagetest.input_nornir_join(...)`; keep the test out of the CI lists |

Corpus folders:

| Folder | Holds | Read by |
|---|---|---|
| `Images/` | Single images and image pairs | `ImageTestBase` (`self.GetImagePath('<file>')`) |
| `Transforms/<TestName>/` | `.mosaic` and `.stos` files for one test | `TransformTestBase` with `TestName` set |
| `Transforms/mosaics/<TestName>/` | A mosaic test's `.mosaic` files and tiles (`Leveled/TilePyramid/<downsample>/`) | `TransformTestBase` (`GetMosaicFiles()`, `GetTileFullPath()`) |
| `PlatformRaw/<format>/` | Raw capture input (`IDOC`, `MRC`, ...) for importer tests | The importer test's own path |
| `VolumeMetaData/` | Volume metadata files | Build-manager tests |

## 2. Keep the input small

- Crop to the region the test needs, and take one section or one pair, not a stack.
- Use the smallest downsample that still shows the behaviour (a pyramid level such as `004`, not full resolution).
- Keep the source's pixel type when the test is about pixel values; otherwise 8-bit PNG.
- Take it from a volume you may share ([Example volumes](https://connectomes.pitt.edu/reference/example-volumes.html)); a test file may end up in
  a public release asset.
- Write down where it came from: volume, section numbers, downsample, and the build stage that made it. For a
  committed fixture this goes in its `README.txt` (as in `tests/fixtures/idoc_690_691/README.txt`); for the corpus,
  in step 4.

Never point a test at a volume on the NAS: tests must run on any machine with the corpus, and must not hold a
production file open.

## 3. Put the file in every copy

The corpus has more than one copy, and nothing syncs them. Copy the file into each one by hand:

| Copy | Used by |
|---|---|
| The dev box corpus, `D:\nornir-testdata` | Tests run on Windows (`TESTINPUTPATH=D:\nornir-testdata`) |
| The copy on the WSL Linux file system named by `NORNIR_TESTDATA_HOST` in `nornir-docker/.env` | The [Nornir programmer shell](nornir-programmer-shell.md), mounted read-only at `/nornir-testdata` |
| The published corpus archive (`TEST_DATA_SETUP.md` says where it is) | New machines; it is refreshed now and then, not on each change |

The container's mount is read-only, so copy from the host. From PowerShell, with the folder of the new file:

```powershell
$Src = 'D:\nornir-testdata\Images\<new file>'
$Wsl = '<NORNIR_TESTDATA_HOST from nornir-docker/.env>'
Copy-Item $Src (Join-Path $Wsl 'Images')
```

A running programmer shell sees the file at once (it is a bind mount); no restart.

## 4. Record it

1. Add a line for the file under its folder in Nornir's `TEST_DATA_SETUP.md`: what it is, where it came from, which
   test reads it, and its size. Say that it is not yet in the published archive and must be copied until the archive
   is refreshed. The `PlatformRaw/MRC/` entry there is the pattern.
2. Mark the test `@pytest.mark.needs_data`, so a run without the corpus can leave it out (`-m "not needs_data"`).
3. Commit `TEST_DATA_SETUP.md` in the umbrella and the test in its package, as in
   [Ship a Nornir change across submodules](ship-a-nornir-change-across-submodules.md). The corpus itself is not in
   git: the umbrella's `.gitignore` ignores `nornir-testdata/`.

## 5. Add it to the CI pack (only for B-class tests)

GitHub's runners have no corpus. Tests in the umbrella's B-class list read a small fixture pack instead: a zip of
selected corpus files, at most 200 MB uncompressed, published as a GitHub Release asset of `nornir-imageregistration`
and cached by the workflows under its tag name.

The current pack is the release `ci-testdata-v1`. A run that can't download it fails. A new file reaches CI like this:

1. Add the file's path to a selection list in `nornir-imageregistration/tests/fixtures/build_ci_testdata.py`
   (`IMAGES`, `IMAGE_SUBDIRS`, `TRANSFORMS` or `TRANSFORM_SUBDIRS`).
2. Build the zip from the full corpus. The script stops with `exceeds 200 MB budget` when the selection is too large:

   ```bash
   python nornir-imageregistration/tests/fixtures/build_ci_testdata.py --testinput "$TESTINPUTPATH" --out /tmp/ci-testdata-v2.zip
   ```

3. Publish it under the **next** tag (`ci-testdata-v2`, ...). Never replace the asset of an existing tag: the
   workflows cache the pack under the tag name and would keep the old one.
4. Change `key: ci-testdata-v1` and the `gh release download` tag to the new tag in both workflows that use it: the
   umbrella's `.github/workflows/unit-tests.yml` and `nornir-imageregistration/.github/workflows/python-app.yml`.
5. Add the test file to the B-class step of both workflows, push, and check that the B-class step ran and passed:
   `gh run view <id>` lists each step.

## Troubleshooting

| Message | Cause | Fix |
|---|---|---|
| `needs_data: test input <path> is missing or empty (TESTINPUTPATH corpus)`, or `AssertionError: False is not true` on an `os.path.exists` line | This copy of the corpus lacks the file. | Copy it in (step 3). |
| The test passes on Windows and skips or fails in the programmer shell | The file is in `D:\nornir-testdata` but not in the WSL copy. | Copy it to the WSL copy (step 3). |
| `/nornir-testdata` is empty in the container | `NORNIR_TESTDATA_HOST` is not set in `nornir-docker/.env`, or the container was made before it was. | Set it, then Rebuild Container ([Nornir programmer shell](nornir-programmer-shell.md)). |
| `ERROR: ... MB exceeds 200 MB budget — trim the selection lists above.` | The CI pack selection is too large. | Crop the new file further, or keep its test out of the B-class list. |
| `release not found` in the CI log, run failed at `Download CI fixture zip` | The workflow names a pack tag that has no release (step 5, items 3 and 4). | Publish the pack under that tag, or put the workflows back on the published tag. |
