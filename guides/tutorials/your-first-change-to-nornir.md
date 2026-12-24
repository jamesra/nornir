# Your first change to Nornir: from clone to a tested pipeline change

In about 30 minutes you will clone Nornir, change the help text of a `nornir-build` pipeline option, run the
pipeline's tests in the Nornir programmer shell, watch a test catch a mistake, and then throw the change away.

Nothing here is committed or pushed. Each step links the how-to that covers it in full; this page walks you through
once, in order.

You need Windows with git, Docker Desktop and the `nornir:dev-cursor-base` image, set up as in
[Start the Nornir programmer shell](../how-to/nornir-programmer-shell.md) steps 1 and 2. The tests here build a
tiny volume in a temporary folder, so you need no test data and no real volume. The shell still needs
`NORNIR_TESTDATA_HOST` set: point it at any empty folder that exists (for example an empty `nornir-testdata` in
your WSL home); tests that need the test corpus skip.

## 1. Clone Nornir into a folder of your own

Nornir is an umbrella repository with one git submodule per package. Use a new folder, not a checkout you already
work in, so throwing the change away cannot touch other work.

1. Open PowerShell in an empty folder with a short path (for example `C:\src`).
2. Clone the `dev` branch with its submodules, then put each submodule on its own branch (a clone leaves them
   detached):

   ```powershell
   git lfs install
   git clone --recurse-submodules -b dev https://github.com/jamesra/nornir.git nornir
   cd nornir
   git lfs pull
   git submodule foreach 'git checkout "$(git config -f "$toplevel/.gitmodules" submodule.$name.branch)"'
   ```

   `git lfs install` is needed once per machine. `git lfs pull` downloads the files Git LFS stores: the Pyre
   installer under `docs/_static/downloads/` (about 140 MB). Without it git lists that file as modified in a fresh
   clone.

3. Check that the tree is clean:

   ```powershell
   git status --short
   git submodule status
   ```

You should see no output from `git status --short`, and every line of `git submodule status` should start with a
space (not `+` or `-`).

Before a real change, read the repository's `AGENTS.md`: it indexes the coding rules. The one that matters most for
a pipeline change is `Self-updating-pipelines` (a volume is rebuilt by re-running pipelines, never by deleting
derived files by hand).

## 2. Start the programmer shell on your clone

The shell is a Linux container with Python, the test tools and a GPU. It mounts the checkout it is started from at
`/workspace`, so start it from your clone, not with `stack.ps1` (which uses your usual checkout).

1. Give the clone a settings file made from the template Nornir ships. From the clone's root in PowerShell:

   ```powershell
   Copy-Item nornir-docker\dev\example.cursor-dev.run.env nornir-docker\.env
   ```

   Open `nornir-docker\.env` and set two things:

   - **Test data:** `NORNIR_TESTDATA_HOST` is the folder the shell reads test data from. Point it at any empty folder
     that exists (see above); tests that need the test corpus skip.
   - **Test output:** `NORNIR_TESTOUTPUT_HOST` is the folder tests write results to. The default is
     `D:/nornir-test-output`; create that folder, or remove the leading `#` on that line and give another one.

   The template holds no token, and its network and data mounts are commented out, so it works as it stands once
   those two are set. You do not need your own machine's settings file here.

2. Start the shell:

   ```powershell
   .\nornir-docker\run-cursor-dev.ps1
   ```

The first start installs the Nornir packages from `/workspace` (a minute or two of `pip` output) and leaves you at a
`bash` prompt in `/workspace`.

To run one command without a prompt (for scripts and agents), pass it with `-Command`. The script runs it after the
same setup, without a TTY, and returns its exit code:

```powershell
.\nornir-docker\run-cursor-dev.ps1 -Command 'pytest nornir-shared/tests -q'
```

## 3. Run the tests before you change anything

You will change the `AdjustAssembledContrast` pipeline, which makes 8-bit images from a section's assembled images
using the display range set at import. Two test files guard it:

- `test_autolevel_assembled.py` builds a small volume and runs the pipeline through the same engine as
  `nornir-build`, so it tests the XML and the Python together.
- `test_pipelines_xml_importable_stages.py` checks that every Python function named in `Pipelines.xml` exists.

In the shell:

```bash
python -m pytest nornir-buildmanager/tests/operations/test_autolevel_assembled.py nornir-buildmanager/tests/pipeline/test_pipelines_xml_importable_stages.py -q
```

You should see `17 passed` (the count grows as tests are added; what matters is no `failed`).

## 4. Change the help text

Leave the shell open. Edit on Windows, in your usual editor.

1. Open `nornir-buildmanager\nornir_buildmanager\config\Pipelines.xml`.
2. Find `<Pipeline Name="AdjustAssembledContrast"`. In its `<Arguments>`, change the `help` of `-OutputFilter` from:

   % check: skip one attribute of an XML file, shown before and after the edit
   ```xml
   help="Filter the 8-bit images are written to"
   ```

   to:

   % check: skip one attribute of an XML file, shown before and after the edit
   ```xml
   help="Name of the new filter that holds the 8-bit images"
   ```

3. Save. Keep the file's Windows (CRLF) line endings; most Windows editors do.

4. In the shell, see the help a user gets:

   ```bash
   nornir-build help AdjustAssembledContrast
   ```

   Under `-OutputFilter OUTPUTFILTER` you should see your new text. The packages are installed editable, so the
   shell reads your file directly; there is nothing to rebuild.

What each element of a pipeline does: [Write a Nornir pipeline stage](../how-to/write-a-nornir-pipeline-stage.md).

## 5. Look at what you changed, from Windows

Run git from PowerShell on Windows, not in the shell:

```powershell
git -C nornir-buildmanager diff --stat
git submodule status
```

You should see `1 file changed, 1 insertion(+), 1 deletion(-)`, and `git submodule status` should show nothing
unusual for `nornir-buildmanager` yet: the change is inside the submodule, not committed, so the umbrella has no new
pointer to record. `git status --short` in the umbrella lists ` m nornir-buildmanager` (lower-case `m`: the submodule
has uncommitted changes).

### Why git runs on Windows

Your clone has Windows line endings on disk, and git on Windows (`core.autocrlf=true`) knows that. The shell's start
script sets the same `core.autocrlf=true` when it mounts a Windows checkout; if it can't, it prints a warning, and
`git status` in the shell then lists hundreds of files as modified although nothing changed. Git LFS files (the Pyre installer under `docs/_static/downloads/`) show as modified in
the shell, because the image has no `git-lfs`. Run git from Windows. If you must use git in the shell,
[Get commits out of a Nornir dev container](../how-to/get-commits-out-of-a-nornir-dev-container.md) says how; the
full rule is Nornir's
[Line endings and encoding](https://github.com/jamesra/nornir/blob/dev/.cursor/rules/Line-endings-and-encoding.mdc).

If `git diff --stat` on Windows shows hundreds of changed lines in `Pipelines.xml`, your editor changed its line
endings: `git -C nornir-buildmanager restore nornir_buildmanager/config/Pipelines.xml` and edit again.

## 6. Watch a test catch a mistake

The pipeline engine looks up each `<PythonCall Function="...">` only when a run reaches it, so a misspelt name would
otherwise fail hours into a build. Break one on purpose.

1. In the same pipeline, find `<PythonCall Function="tile.AutolevelAssembledImage"` and change the lower-case `l` in
   `Autolevel` to `L` (`tile.AutoLevelAssembledImage`). Save.
2. In the shell, run the tests again:

   ```bash
   python -m pytest nornir-buildmanager/tests/operations/test_autolevel_assembled.py nornir-buildmanager/tests/pipeline/test_pipelines_xml_importable_stages.py -q
   ```

   You should see `7 failed`. The pipeline tests log
   `Stage implementation not found: nornir_buildmanager.operations.tile.AutoLevelAssembledImage`, and
   `test_every_stage_resolves` names the reference it could not find:
   `StageRef(module='nornir_buildmanager.operations', function='tile.AutoLevelAssembledImage'): 'function not found'`.

3. Put the `l` back, save, and run the tests again. You should see no `failed`.

The full list of pipeline error messages and their fixes is in
[Write a Nornir pipeline stage](../how-to/write-a-nornir-pipeline-stage.md), Troubleshooting.

## 7. Throw the change away

1. Leave the shell with `exit`.
2. In PowerShell on Windows:

   ```powershell
   git -C nornir-buildmanager restore nornir_buildmanager/config/Pipelines.xml
   git status --short
   git submodule status
   ```

3. When you no longer need the clone, delete its folder.

You should see no output from `git status --short` and no `+` in `git submodule status`. The copied settings file
`nornir-docker\.env` is ignored by git, so it does not show.

## What you did, and what a real change adds

You changed what a user sees in `nornir-build help`, saw it in the shell, and ran the tests that guard the
pipeline. A real change goes on from step 5:

1. Commit inside `nornir-buildmanager` on its `dev` branch, then commit the new submodule pointer in the umbrella,
   and push the submodule first ([Build and test the tools from source](https://github.com/jamesra/Viking/blob/dev/guides/how-to/build-and-test-from-source.md),
   Nornir step 4). There are no feature branches or pull requests.
2. A change to what a stage does to the images (contrast, geometry, resolution) changes what annotators trace: say so
   in the pipeline's `Help`, and record the reason in `docs/publication_notes.md`
   ([Write a Nornir pipeline stage](../how-to/write-a-nornir-pipeline-stage.md)).
3. Pushing does not change a running build appliance. A new image does
   ([From a commit to a running service](https://github.com/jamesra/Viking/blob/dev/guides/explanation/from-a-commit-to-a-running-service.md)).

Next: [How Nornir builds a volume](https://connectomes.pitt.edu/explanation/nornir-tem-pipeline.html), to see where `AdjustAssembledContrast`
and the other pipelines sit, and [Write a Nornir pipeline stage](../how-to/write-a-nornir-pipeline-stage.md), to add
a stage of your own.

## Troubleshooting

| What you see | Cause | Fix |
|---|---|---|
| `Missing host test data configuration. Do one of: ...` | The clone has no `nornir-docker\.env`. | Step 2.1. |
| `git status --short` right after the clone shows ` M docs/_static/downloads/Pyre-<version>-Setup.exe` | Git LFS has not downloaded the Pyre installer. | `git lfs install` once per machine, then `git lfs pull` in the clone (step 1). |
| `git status` in the shell lists hundreds of modified files | Git in Linux sees Windows line endings as changes. | Run git from Windows (step 5). |
| `Found orphan containers (...) for this project` | Compose found containers from other stacks started from a `nornir-docker` folder. | Harmless; ignore it. |
| `+` before `nornir-buildmanager` in `git submodule status` | The submodule is on a different commit from the one the umbrella records. | In a throwaway clone, `git submodule update --init` puts it back. |
| Tracebacks with `D:\...` paths inside Linux | Old `__pycache__` folders written by Windows Python. | Delete the `__pycache__` folders. |
