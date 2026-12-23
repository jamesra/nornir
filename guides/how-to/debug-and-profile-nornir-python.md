# Debug and profile Nornir Python in the programmer shell

Stop at a line, step through code, see where a running test or build is stuck, and find where its time goes, inside
the Nornir programmer shell.

Start the shell first ([Start the Nornir programmer shell](nornir-programmer-shell.md)). Debugging a build on the
compute host's appliance is on the Nornir site: [Debugging](https://nornir.github.io/deployment/debugging.html),
"Python: debugpy".

| You want to | Use | Section |
|---|---|---|
| Stop at a line in a test or a stage and look at the variables | `pdb` | 1 |
| Step through code in VS Code or Cursor | `debugpy` | 2 |
| See where a running test or build is now, without stopping it | `py-spy dump` | 3 |
| Stop a running process and look around | `python -m pdb -p` | 3 |
| Find where the time goes | `py-spy record` | 4 |
| A hang or crash inside compiled code (CuPy, NumPy, ImageMagick) | `py-spy dump --native`, then `gdb` | 5 |

## Before you start

**Attaching needs ptrace.** The shell's compose file grants it (`cap_add: SYS_PTRACE`, `seccomp:unconfined`). If you
add the NAS-share override, that override replaces both lists and must name them again; the example override does.

**Check that py-spy is in your image:**

```bash
py-spy --version
```

If an old image lacks it, install it for this session with
`pip install py-spy` (the shell is removed when you leave it, so the install goes with it), or rebuild the image
once from the checkout in PowerShell:

```powershell
docker compose -f nornir-docker/compose.cursor-dev.yaml build cursor-dev
```

**A second terminal in the same shell.** Attaching (sections 3 to 5) needs a second terminal in the container
that runs the test or build. In the first terminal, print the container's id:

```bash
hostname
```

Then, in PowerShell:

```powershell
docker exec -it <that id> bash
```

Attach only to containers you started. Other people and agents run their own Nornir containers on the same machine.

## 1. Stop at a line with pdb

Run the test and open the debugger where it fails:

```bash
python -m pytest nornir-buildmanager/tests/operations/test_autolevel_assembled.py -x --pdb
```

To stop at a line of your choice, put `breakpoint()` on that line and run the test again; pytest stops capturing
output while you are in the debugger. Remove the line before you commit.

To debug a pipeline run instead of a test, add `-debug` to `nornir-build` (the TEM scripts always pass it). With
`-debug` a stage's exception is not caught and logged, so it reaches the debugger:

```bash
python -m pdb -m nornir_buildmanager -debug <volume> <Pipeline> <options>
```

Type `c` to start; at the exception, `w` shows the stack and `p <name>` a variable.

`pdb` works only in the process you started. Stages that hand work to a process pool run it in worker processes
that have no terminal: a `breakpoint()` there does not stop. Use section 3 on the worker's PID.

## 2. Step through code with debugpy

The image has no debugpy. Install it, then start the test under it:

```bash
pip install debugpy
python -Xfrozen_modules=off -m debugpy --listen 127.0.0.1:5678 --wait-for-client -m pytest nornir-buildmanager/tests/operations/test_autolevel_assembled.py -x
```

Without `-Xfrozen_modules=off` debugpy warns `It seems that frozen modules are being used, which may make the
debugger miss breakpoints`.

The test waits. In VS Code or Cursor opened in the container (**Reopen in Container**, see
[Start the Nornir programmer shell](nornir-programmer-shell.md)), add this entry to your `launch.json` and start it:

```json
{
    "name": "Attach: debugpy in the programmer shell",
    "type": "debugpy",
    "request": "attach",
    "connect": { "host": "127.0.0.1", "port": 5678 },
    "justMyCode": false
}
```

The editor runs inside the same container, so it reaches `127.0.0.1:5678`. The compose file publishes no port, so
an editor on Windows cannot. PyCharm's Docker Compose interpreter has its own debugger; use its **Debug** button
instead.

## 3. See where a running process is

Find the process in the second terminal:

```bash
ps -eo pid,ppid,etime,cmd | grep -E '[p]ytest|[n]ornir_buildmanager' | cut -c1-150
```

A `nornir-build` run is one main process (`-m nornir_buildmanager` or `nornir-build` in the command) and its pool
workers, which show `multiprocessing.forkserver` in the command and the main process as parent. Use the main PID
unless a worker is the one you want.

**Print every thread's Python stack, without stopping the process:**

```bash
py-spy dump --pid <pid>
```

The main process of a stage waiting on its pool looks like this (shortened):

```text
Thread 778 (idle): "MainThread"
    ApplyResult.wait (multiprocessing/pool.py:765)
    MultiprocessThreadPool.wait_completion (nornir_pools/multiprocessthreadpool.py:636)
    Prune (nornir_imageregistration/image_stats.py:239)
    PruneObj.CalculatePruneScores (nornir_buildmanager/operations/pruneobj.py:323)
    PipelineManager.ProcessPythonCall (nornir_buildmanager/pipelinemanager.py:1164)
```

Read it from the bottom of the Nornir frames up: the stage function (`CalculatePruneScores`) sits just above
`ProcessPythonCall`. Here it waits for its workers; dump a worker's PID to see what they do. Run `dump` two or three
times: a frame that never changes is where it is stuck.

**Stop it and look around:** Python 3.14 can attach pdb to a running process:

```bash
python -m pdb -p <pid>
```

The process stops where it is and you get a `(Pdb)` prompt. `quit` or Ctrl+D detaches, and the process carries on.

## 4. Find where the time goes

Record a run from its start; the flame graph is written when it ends:

```bash
py-spy record --subprocesses --rate 20 -o /tmp/nornir-test-output/profile.svg -- python -m pytest nornir-buildmanager/tests/operations/test_autolevel_assembled.py -q
```

Or attach to a run that is already going for a fixed time:

```bash
py-spy record --pid <pid> --subprocesses --rate 20 --duration 30 -o /tmp/nornir-test-output/profile.svg
```

`/tmp/nornir-test-output` is `D:\nornir-test-output` on Windows (`NORNIR_TESTOUTPUT_HOST`): open the `.svg` in a
browser. Each bar is a function; its width is the share of samples it was on the stack. For a zoomable view, add
`--format speedscope` and open the file in [the speedscope viewer](https://www.speedscope.app/) (the file stays in your browser).

- `--subprocesses` follows the pool workers, where most stages do their work. Without it you see only the main
  process waiting.
- `--native` adds frames from compiled code (NumPy, CuPy, OpenCV), so time spent there gets a name instead of a
  single Python line.
- `py-spy top --pid <pid>` shows a live table instead of a file.

## 5. A hang or crash in compiled code

Start with `py-spy dump --native --pid <pid>`: it shows the C frames under each Python frame, for example
`clock_nanosleep (libc.so.6)` under `time.sleep`.

For more, install gdb for this session and print the C stack:

```bash
apt-get update && apt-get install -y gdb
gdb -p <pid> -batch -ex "thread apply all bt 20"
```

gdb prints C frames only; its `py-bt` command fails on this image's Python
(`Error occurred in Python: Cannot access memory at address 0x0`), so take the Python stack from
`py-spy dump`. `strace -p <pid>` (in the image) shows which system call a process is blocked in, for example a read
from a NAS share that stopped answering.

## Troubleshooting

| Message | Cause | Fix |
|---|---|---|
| `Error: Permission denied (os error 13)` from `py-spy` | The container has no `SYS_PTRACE`. | Start the shell with `stack.ps1 nornir-dev shell` or `run-cursor-dev.ps1`. With the NAS-share override, check that it names `SYS_PTRACE` and `seccomp:unconfined`. Then start a new shell: the setting applies when the container is created. |
| `bash: py-spy: command not found` | An old image without it. | "Before you start". |
| `py-spy> 26.25s behind in sampling, results may be inaccurate. Try reducing the sampling rate` | `--subprocesses` samples every pool worker. | Lower `--rate` (20 or 10), or record one worker's PID without `--subprocesses`. |
| `ModuleNotFoundError: No module named 'debugpy'` | debugpy is not in the image. | `pip install debugpy` (section 2). |
| A `breakpoint()` in a stage never stops | The code runs in a pool worker. | Section 3: `python -m pdb -p <worker pid>`, or `py-spy dump`. |
| `py-spy dump` or `pdb -p` fails on a process debugpy is attached to | Only one tracer can attach at a time. | Detach the debugger first. |

## Less common

- **cProfile** for exact call counts, main process only:
  `python -m cProfile -o /tmp/nornir-test-output/run.pstats -m pytest <test>`, then
  `python -m pstats /tmp/nornir-test-output/run.pstats` and `sort cumulative`, `stats 20`.
- **Pyre** writes its own phase timings and profiles: `NORNIR_PHASE_PROFILE_LOG` and `NORNIR_PHASE_PROFILE_PSTATS`
  ([Nornir configuration reference](https://nornir.github.io/deployment/configuration_reference.html)).
- **Log lines instead of a debugger:** [Read a Nornir build log](https://connectomes.pitt.edu/how-to/read-a-nornir-build-log.html).
