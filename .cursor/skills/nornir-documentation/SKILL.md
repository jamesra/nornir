---
name: nornir-documentation
description: Build and deploy the umbrella Sphinx monodoc under docs/; align package READMEs with nornir.github.io.
---

# Nornir documentation

Use when editing `docs/`, changing GitHub Pages deploy, or adjusting package `README.md` / `README.rst` files that point at the public manual. This skill is build/deploy procedure only; policy (short READMEs, no hand-edit of `nornir.github.io`, RST vs Markdown, Pyre in-app help) is in [`.cursor/rules/Documentation-and-monodoc.mdc`](../../rules/Documentation-and-monodoc.mdc).

## Build locally

From the monorepo root (Python 3.13+ recommended):

```bash
pip install -r docs/requirements.txt
pip install -e nornir-shared
pip install -e nornir-pools --no-deps && pip install "six>=1.16" "numpy>=1.26" "matplotlib>=3.8"
pip install -e nornir-imageregistration --no-deps && pip install "scipy>=1.11" "Pillow>=10.2" "pydantic>=2.9.2" "scikit-image>=0.25.1" "hypothesis>=6.96"
pip install -e nornir-buildmanager --no-deps && pip install "validators>=0.23" "python-dotenv>=1.0.1"
sphinx-build -b html docs docs/_build/html
```

Open `docs/_build/html/index.html`. On Unix with `make`: `make -C docs html`.

## Where things live

- Sources: `docs/` (RST primary; MyST for `.md`).
- Version banner: repo-root `VERSION` (read in `docs/conf.py`).
- CI: `.github/workflows/docs.yml` builds on PRs; on `main`/`master` push it deploys to `nornir/nornir.github.io` when secret `NORNIR_ORG_GITHUB_IO_DEPLOY_TOKEN` is set (otherwise publish is skipped with a warning).
- Human-facing publish instructions: `docs/development/publishing_documentation.rst`.
- Pyre controls: mouse/keyboard text in `nornir-pyre/pyre/README.txt` (Help dialog); public narrative in the Pyre how-to [Correct a registration in Pyre](https://connectomes.pitt.edu/how-to/correct-a-registration-in-pyre.html) (source `D:\src\git\connectomes-docs\source\how-to\correct-a-registration-in-pyre.md`); root `README.rst` stays a short landing page.