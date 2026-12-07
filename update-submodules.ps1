<#
.SYNOPSIS
  Fetch submodule remotes and fast-forward each package to the branch tip recorded in .gitmodules.

.DESCRIPTION
  Solves parent-monorepo drift: after submodule repos move on their tracking branches,
  the umbrella still pins old SHAs until those pointers are updated and committed here.

  This script:
    1. Syncs submodule URLs from .gitmodules
    2. Checks every package before changing anything: fetches origin, then refuses (listing
       every problem) if any package is not initialized, lacks origin/<branch>, has
       uncommitted changes to tracked files, or has local commits that are not on its remote
       branch (on HEAD, detached or not, or on the local <branch>)
    3. For each package: git switch <branch>, then git merge --ff-only origin/<branch>.
       <branch> is the package's `branch =` in .gitmodules (dev if unset). A fresh clone's
       detached checkouts end up on their branch; nothing is ever merged with a merge commit.
    4. Prints `git status` so you can review and commit the updated pointers

  Git cannot auto-commit parent pointer bumps; after this script, commit (and push)
  the changed submodule entries in the umbrella when the new tips are intentional.

.PARAMETER Commit
  Stage .gitmodules and every submodule path and commit them with -Message.
  Use it only when every moved pointer is intended.

.PARAMETER Message
  Commit message used with -Commit.

.NOTES
  Problem this solves: forgetting to bump the parent after pushing submodule work
  (e.g. nornir-pyre) leaves clones and CI on stale SHAs.

  The update step was rewritten (2026-12) because `git submodule update --remote --merge`
  made a local merge commit in a package that was ahead of its remote, left detached
  packages detached, and stopped part way (exit 128) on a dirty file. The checks now run
  for all packages first, and the update only fast-forwards.
#>
[CmdletBinding()]
param(
    [switch]$Commit,
    [string]$Message = 'Bump submodules to current tracking-branch tips.'
)

$ErrorActionPreference = 'Stop'
$RepoRoot = $PSScriptRoot
Set-Location -LiteralPath $RepoRoot

Write-Host 'Syncing submodule URLs from .gitmodules ...'
git submodule sync --recursive
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# Package path -> branch, from .gitmodules
$packages = @()
foreach ($line in @(git config --file .gitmodules --get-regexp '^submodule\..*\.path$')) {
    $parts = $line -split '\s+', 2
    $name = $parts[0] -replace '^submodule\.', '' -replace '\.path$', ''
    $path = $parts[1]
    $branch = git config --file .gitmodules --get "submodule.$name.branch"
    if (-not $branch) { $branch = 'dev' }
    $packages += [pscustomobject]@{ Path = $path; Branch = $branch }
}

# Phase 1: check every package; change nothing in any working tree.
Write-Host 'Checking packages (fetch origin, uncommitted changes, unpushed commits) ...'
$problems = @()
foreach ($pkg in $packages) {
    $p = $pkg.Path
    $b = $pkg.Branch
    if (-not (Test-Path -LiteralPath (Join-Path $p '.git'))) {
        $problems += "${p}: not initialized (run: git submodule update --init -- $p)"
        continue
    }
    git -C $p fetch origin --prune --quiet
    if ($LASTEXITCODE -ne 0) {
        $problems += "${p}: git fetch origin failed"
        continue
    }
    git -C $p rev-parse --verify --quiet "refs/remotes/origin/$b" | Out-Null
    if ($LASTEXITCODE -ne 0) {
        $problems += "${p}: origin/$b does not exist"
        continue
    }
    $dirty = @(git -C $p status --porcelain=v1 --untracked-files=no)
    if ($dirty.Count -gt 0) {
        $problems += "${p}: uncommitted changes in $($dirty.Count) file(s)"
    }
    $headAhead = [int](git -C $p rev-list --count HEAD --not --remotes=origin)
    if ($headAhead -gt 0) {
        $problems += "${p}: HEAD has $headAhead commit(s) not on any origin branch"
    }
    git -C $p show-ref --verify --quiet "refs/heads/$b"
    if ($LASTEXITCODE -eq 0) {
        $branchAhead = [int](git -C $p rev-list --count "refs/heads/$b" --not "refs/remotes/origin/$b")
        if ($branchAhead -gt 0) {
            $problems += "${p}: local $b has $branchAhead commit(s) not on origin/$b"
        }
    }
}

if ($problems.Count -gt 0) {
    Write-Host ''
    Write-Host 'Refusing to update; nothing was changed. Fix these first (commit and push, or discard):'
    foreach ($msg in $problems) { Write-Host "  $msg" }
    exit 1
}

# Phase 2: switch each package to its branch and fast-forward it.
Write-Host 'Fast-forwarding packages to origin/<branch> ...'
foreach ($pkg in $packages) {
    $p = $pkg.Path
    $b = $pkg.Branch
    $current = git -C $p branch --show-current
    if ($current -ne $b) {
        git -C $p switch --quiet $b
        if ($LASTEXITCODE -ne 0) { Write-Host "${p}: git switch $b failed"; exit $LASTEXITCODE }
    }
    git -C $p merge --ff-only --quiet "origin/$b"
    if ($LASTEXITCODE -ne 0) { Write-Host "${p}: git merge --ff-only origin/$b failed"; exit $LASTEXITCODE }
    Write-Host ("  {0,-26} {1,-7} {2}" -f $p, $b, (git -C $p log -1 --format='%h %s'))
}

Write-Host ''
Write-Host 'Parent status (commit submodule path changes to lock new tips):'
git status -sb
git submodule status

# Detect staged/unstaged gitlink changes
$subDiff = git diff --submodule=short HEAD
if (-not $subDiff -and -not (git diff --cached --submodule=short HEAD)) {
    Write-Host ''
    Write-Host 'No submodule pointer changes relative to HEAD.'
    exit 0
}

if ($Commit) {
    $paths = @($packages | ForEach-Object { $_.Path })
    git add -- .gitmodules @paths
    git diff --cached --quiet
    if ($LASTEXITCODE -ne 0) {
        git commit -m $Message
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        Write-Host 'Committed submodule pointer update.'
    }
    else {
        Write-Host 'Nothing staged to commit (pointers already match HEAD).'
    }
    git status -sb
}
else {
    Write-Host ''
    Write-Host 'Review the diff, then commit the updated gitlinks (and .gitmodules if changed).'
    Write-Host 'Or re-run:  .\update-submodules.ps1 -Commit'
}
