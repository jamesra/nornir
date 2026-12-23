# Run the Cursor worker

Run Cursor's self-hosted cloud agent for the Nornir repository on a Windows dev box.

The `nornir-cursor-worker` stack starts the `nornir:cursor-worker` image. It connects out to Cursor, clones Nornir
from GitHub into a new empty folder for each run, and works there; it never touches your own checkout.

## Before you start

`D:\Docker\stack.ps1` (step 4) is a launcher written by connectomes-deploy's setup script. If it is missing, set up
the host layout first: [Nornir programmer shell](nornir-programmer-shell.md), "Before you start".

## 1. Create its folders

Once, in PowerShell 7, from your connectomes-deploy checkout:

```powershell
pwsh .\Initialize-DockerHost.ps1 -Stacks nornir-cursor-worker -NornirRepoRoot D:\src\git\nornir
```

It writes `D:\Docker\Run\nornir-cursor-worker\nornir-cursor-worker.run.env` (the settings file) and, from the Nornir
checkout, the image build settings `.build.nornir-dev-cursor-base.env` and `.build.nornir-cursor-worker.env` in
`D:\Docker\Builds\nornir\`. Runs work under `D:\Docker\Work\` (`DOCKER_WORK_DIR`). It never overwrites a file that
exists.

## 2. Fill in the settings

In `D:\Docker\Run\nornir-cursor-worker\nornir-cursor-worker.run.env` set `CURSOR_API_KEY` (required) and
`GITHUB_TOKEN`. The token reaches only the container, never your PowerShell session. Every key:
[Nornir configuration reference](https://nornir.github.io/deployment/configuration_reference.html).

## 3. Build the image

```powershell
cd D:\Docker\Builds\nornir
.\build-nornir-images.ps1 -Images cursor-worker
```

This also builds `nornir:dev-cursor-base`, which the worker image starts from.

## 4. Start the worker

```powershell
D:\Docker\stack.ps1 nornir-cursor-worker up
```

Each run gets a new empty folder under `D:\Docker\Work\nornir-cursor-worker\` mounted at `/workspace`, and
the container clones into it.

## 5. Clean up old run folders

```powershell
.\nornir-docker\Cleanup-CursorWorkerClones.ps1 -WhatIf
.\nornir-docker\Cleanup-CursorWorkerClones.ps1
```

It skips folders a container still uses and clones with uncommitted changes. Add `-Confirm:$false` to skip the
prompts.

## Troubleshooting

| Message | Cause | Fix |
|---|---|---|
| `Stack nornir-cursor-worker is not configured.` with `CURSOR_API_KEY is empty or a placeholder` | Step 2 not done. | Set the key. |
| `Unknown stack 'nornir-cursor-worker'` | `NORNIR_REPO_ROOT_HOST` is not set in `D:\Docker\Run\_host\host.env`. | Set it to the Nornir checkout. |

## Less common

The launcher passes other switches to `nornir-docker\start-cursor-worker.ps1`: `-Rebuild`, `-Gpu`, `-Detach`,
`-RemoveCloneAfter` (delete the run folder afterwards unless it has changes), and `-DevParityMounts` (the same test
data, `/data`, test output and NAS mounts as the programmer shell). `Get-Help .\nornir-docker\start-cursor-worker.ps1
-Full` lists the rest.

Nothing uses a `D:\Docker\mounted-configs\nornir-cursor-worker\` folder; the launcher warns while one exists, and
`Cleanup-CursorWorkerClones.ps1` also cleans it. Delete it once its runs are no longer needed.
