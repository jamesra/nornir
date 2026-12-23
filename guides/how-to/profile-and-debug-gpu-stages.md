# Profile and debug GPU (CuPy) stages

Find out whether a Nornir stage ran on the GPU, why it ran out of GPU memory, how much memory it held, and whether
its GPU result matches the CPU result.

Nornir runs a stage on CuPy (GPU) when it can, and on NumPy (CPU) otherwise; the same code serves both. Background on
the two paths, and why some stages are slower on the GPU, is on the Nornir site:
[CPU and GPU](https://nornir.github.io/performance/gpu.html). The log messages and what an operator does about them
are in [Nornir build log messages](https://connectomes.pitt.edu/reference/nornir-build-messages.html), section GPU. General Python debugging
(pdb, py-spy) is in [Debug and profile Nornir Python](debug-and-profile-nornir-python.md). Every `NORNIR_*` variable
on this page, with its default and accepted values, is in the Nornir
[configuration reference](https://nornir.github.io/deployment/configuration_reference.html#runtime-tuning-environment-variables).

## Before you start: is the GPU free?

The workstation's GPU is shared with the segmentation servers, SAM2 training and other Nornir builds. A GPU test or
profile run next to them measures the contention, not your code, and can push them out of memory. On Windows, in
PowerShell:

```powershell
nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu --format=csv
docker ps --format "{{.Names}}" | Select-String "segmentation|sam2|nornir"
```

If a training run or a segmentation server is using the GPU, don't run GPU tests or profiles; to
pause a run, ask the person who runs your server. Containers do
not show up by name in `nvidia-smi`'s process list on Windows, so check `docker ps` too.

The [Nornir programmer shell](nornir-programmer-shell.md) starts with the GPU (`gpus: all`).

## 1. Check which backend a run used

`nornir-build` takes `-computational_library cupy`, `numpy` or `detect` (the default). `detect`
asks for CuPy only when a CUDA device answers; on a `nornir:cupy` image without a GPU it uses NumPy and logs once:

```text
CuPy is installed but no CUDA device answered (CUDARuntimeError: cudaErrorInsufficientDriver: CUDA driver version is insufficient for CUDA runtime version); using the NumPy backend. Set NORNIR_COMPUTATIONAL_LIBRARY=numpy to skip this check.
```

The TEM scripts pass the option for you
([Run the TEM scripts](https://connectomes.pitt.edu/how-to/run-the-tem-scripts.html)).

If CuPy was asked for but the GPU does not answer, the run carries on, on the CPU, and logs this warning:

```text
CuPy runtime probe failed; using NumPy backend (NORNIR_COMPUTATIONAL_LIBRARY=..., CUDA_VISIBLE_DEVICES=...). ...
```

Search a log for it ([Read a Nornir build log](https://connectomes.pitt.edu/how-to/read-a-nornir-build-log.html) says where the files are):

```bash
grep -l "CuPy runtime probe failed" <volume>/logs/*.txt
```

Inside a process, `NORNIR_COMPUTATIONAL_LIBRARY` holds the backend actually in use and
`NORNIR_COMPUTATIONAL_LIBRARY_REQUESTED` the one asked for; they differ after such a fallback.

**Pool workers always run NumPy.** A stage that hands work to a process pool runs that part on the CPU, whatever the
main process uses; CuPy arrays are copied to the host on the way. Only the StosBrute GPU workers (`-GpuWorkers`) open
their own CUDA context. A GPU profile of the main process therefore misses the pool part.

To force the CPU for a comparison, run the same command with `-computational_library numpy`.

## 2. Read an out-of-memory error

Nornir treats these as GPU out-of-memory: CuPy's `OutOfMemoryError`, a plain `MemoryError: std::bad_alloc` (Thrust,
which `cupy.median` uses, allocates outside CuPy's pool), and any error whose text holds `out of memory`,
`CUFFT_ALLOC_FAILED`, `cudaErrorMemoryAllocation` or `CUBLAS_STATUS_ALLOC_FAILED`.

Only two places catch them:

| Where | What happens |
|---|---|
| Tile assembly (`AssembleTiles` pipeline) | A strip is at most 134 megapixels and at most what the CuPy pool limit holds at 24 bytes per pixel, so lanes sharing a card seldom run out. The strip is retried after waits of 5, 30 and 120 s, each time after returning this process's cached GPU memory and dropping prefetched tiles. If it still fails, the section's remaining tiles are assembled on NumPy. The CuPy pool is capped from the device's free memory when the section starts (`CuPy pool for tile assembly capped at <n> GiB`). |
| StosBrute pairs (`AlignSections`, `StosBruteAll`) | The pair is retried after the same waits. A pair that needs more than the worker's pool cap is not retried (waiting cannot help). GPU workers then hand an out-of-memory pair back to the executor, which queues it again up to 6 times and then runs it on NumPy; only a pair over the pool cap is held and run alone ([Run brute-force registration on GPU workers](https://connectomes.pitt.edu/how-to/run-brute-force-registration-on-gpu-workers.html)). A worker whose CUDA context fails stops taking pairs and is replaced. |

Anywhere else an out-of-memory error stops the stage with the CuPy traceback. To see why:

1. Look at the GPU while it runs, every 2 seconds, in PowerShell:

   ```powershell
   nvidia-smi --query-gpu=memory.used,memory.total --format=csv -l 2
   ```

2. Check what else ran at the time (`docker ps`, other builds on the
   [build dashboard](https://connectomes.pitt.edu/how-to/watch-builds-on-the-dashboard.html)). On the workstation, most out-of-memory errors in assembly
   and StosBrute came from another job on the same GPU.
3. Log the memory Nornir itself holds (section 3).

Each CuPy process keeps its peak memory in its pool until it ends or returns it
(`nornir_imageregistration.ReleaseCupyMemoryPools()`), so `nvidia-smi` shows a process's peak, not what it uses now.

## 3. Log GPU memory during grid refine

`NORNIR_LOG_GPU_MEM=1` logs the CuPy pool of mosaic grid refine (`RefineGridMosaic`, the `GridTransform` step of the
`Mosaic` pipeline) at the start, before and after each pass's prewarp, after each pass's release, and at the end:

```text
GPU mem [_refine_tileset pass 1 before prewarp]: used_bytes=<n> total_bytes=<n>
```

`used_bytes` is what live arrays hold; `total_bytes` is what the pool has taken from the GPU. Set it for the run, in
the programmer shell or the build appliance:

```bash
NORNIR_LOG_GPU_MEM=1 nornir-build -debug -computational_library cupy Mosaic <volume> -Sections <n>
```

The lines are at info level, so they reach the volume's log file only with `-debug`.
Any of `1`, `true`, `yes`, `on` turns it on. It covers grid refine only, and only CuPy's pool: memory that Thrust,
cuFFT plans or other processes hold shows in `nvidia-smi` only.

For time instead of memory, `NORNIR_REFINE_PHASE_TIMING=1` logs per-pass phase times
([Profiling](https://nornir.github.io/performance/profiling.html) on the Nornir site), and `py-spy record --native`
shows time spent inside CuPy calls ([Debug and profile Nornir Python](debug-and-profile-nornir-python.md), section 4).
GPU work is asynchronous: a Python line that launches a kernel returns at once, and the time shows up at the next line
that waits for the result (often a `.get()`, `float()` or a copy to the host).

## 4. Check that GPU and CPU agree

A change to code with a GPU path must give the same result on both backends, within a stated tolerance: the
registration decides where every tile and section lands, and so where a traced process or synapse sits.

**Grid refine on a real section.** `verify_cpu_vs_batched.py` refines RC2 section 0690 from the test data on two
backends, each in its own process, and compares the control points (mean below 1 and max below 3 working-resolution
pixels). It needs the GPU and `TESTINPUTPATH` with that section. In the programmer shell:

```bash
python nornir-imageregistration/scripts/verify_cpu_vs_batched.py --batched-vs-batched
```

Exit 0 means they match. Without an option it compares serial NumPy with batched CuPy; `--cpu-batched-parity`
compares the two NumPy paths. CI does not run it (no GPU); the test `test_batched_refine_parity.py` runs it when CuPy
is present.

**A parity test for your change.** Run the function once per backend in the same test and compare with
`numpy.testing.assert_allclose`. Mark it `@pytest.mark.gpu`, and skip it when the GPU does not answer the way the
`cupy_backend` fixture in `nornir-buildmanager/tests/operations/test_stos_brute_all.py` does: switch to CuPy, and skip
if `nornir_imageregistration.UsingCupy()` is still false; `nornir_imageregistration.HasCudaDevice()`
answers the same question directly, and the package's own GPU tests skip on it. Checking only `HasCupy()` is not
enough (it is true without a GPU), and calling `cupy.cuda.runtime.getDeviceCount()` at import fails collection on a machine without one
([Run the Nornir test suites](run-the-nornir-test-suites.md), troubleshooting). Restore the previous backend at the end:
the backend is per process and later tests inherit it.

**The out-of-memory paths without a GPU.** The section fallback and the StosBrute worker recovery are tested with
mocks on NumPy, so they run on any machine:

```bash
python -m pytest -q nornir-buildmanager/tests/operations/test_assembly_gpu_oom_fallback.py nornir-buildmanager/tests/operations/test_gpu_worker_recovery.py
python -m pytest -q nornir-buildmanager/tests/operations/test_stos_brute_all.py -k oom
```

The strip retry has its own test, `nornir-imageregistration/tests/test_generate_optimized_tiles_gpu_oom.py`; in a
container without a GPU it did not finish in 4 minutes (2026-12-06), so give it a time limit (`timeout 300 python -m pytest ...`). Extend these tests when
you change what counts as out of memory or what happens after it.

## Troubleshooting

| Message | Cause | Fix |
|---|---|---|
| `CuPy runtime probe failed; using NumPy backend ...` | The container has no GPU, or the driver is too old for the image's CUDA. | Start the container with the GPU; update the Windows NVIDIA driver. |
| `CuPy is installed but no CUDA device answered (...); using the NumPy backend.` | The same, found before CuPy was chosen: the run uses the CPU. | Start the container with the GPU if you meant to use it; otherwise set `NORNIR_COMPUTATIONAL_LIBRARY=numpy` to skip the check. |
| `cudaErrorInsufficientDriver: CUDA driver version is insufficient for CUDA runtime version` | Same, raised directly by CuPy: `NORNIR_COMPUTATIONAL_LIBRARY=cupy` was set, an explicit request that is not downgraded. | Same, or set `NORNIR_COMPUTATIONAL_LIBRARY=numpy`. |
| `RuntimeError: Cupy untested in a child process; pass allow_in_child=True ...` | Code in a pool worker asked for CuPy. | Keep GPU work in the main process, or use a spawn-context worker as StosBrute does. |
| `RuntimeError: Cupy refused in a forked child process ...` | A forked worker asked for CuPy. | Same. |
| `GPU out of memory assembling strip at column <n>; released cached GPU memory and stopped prefetching, retry <i> of <n> in <s> s` | Another process holds GPU memory. | Nothing if it recovers; section 2 if it repeats. |
| An out-of-memory traceback from a stage other than AssembleTiles or StosBrute | No retry there. | Section 2; free the GPU and run the stage again, or run it with `-computational_library numpy`. |
| The GPU run is slower than the CPU run | Host-device copies dominate; known for grid refine. | Read [CPU and GPU](https://nornir.github.io/performance/gpu.html) before you move a stage. |

## Less common

- `NORNIR_ASSEMBLE_SERIAL_GPU=1` makes CuPy assembly use the serial `TilesToImage` instead of the threaded one, to
  tell a threading fault from a GPU fault.
- `NORNIR_GPU_CONTRAST_BATCH_MB`, `NORNIR_GPU_CONTRAST_LOAD_BUDGET_MB` and `NORNIR_GPU_PYRAMID_BATCH_MB` size the
  host memory feeding the GPU in contrast and pyramid stages
  ([Nornir configuration reference](https://nornir.github.io/deployment/configuration_reference.html#runtime-tuning-environment-variables)).
