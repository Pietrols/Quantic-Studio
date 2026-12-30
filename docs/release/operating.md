# Operating notes

## Install

You need Git, uv, pnpm 11 and Node 26 (`.nvmrc`). From the repository root:

    uv sync --all-packages --locked
    pnpm install --frozen-lockfile

The first install loads packages. After that every study runs without a network; the service listens on 127.0.0.1 only.

## Start

    uv run qe-api --project-root <folder with your projects>
    pnpm --filter qe-web dev

Open <http://127.0.0.1:5173>. Solar PV and PLC projects are under Window, Solar PV and PLC workspaces. Without the workbench: `uv run qe power --help`.

## Where your work is

A project is a folder: `network.json`, `studies.json`, `diagrams.json` and `results/`. All of it is text.

- **Backup**: copy the folder. **Restore**: copy it back. Results keep their input hash, so an old result still shows whether it fits the present data.
- Two people on one project: use Git on the folder. The workbench refuses to overwrite a file that changed underneath it.

## Upgrade and way back

1. Copy your projects.
2. Fetch the new version, run both install commands again.
3. Open a project and run a load flow.

New versions read networks 1.0.0 and 1.1.0. A network of version 0.2 opens with File, Import network, and becomes a new project;
the old folder stays as it was. To go back, check out the old version: it opens the old folder.

## Before a release

    uv run python tools/release/qualify.py

Install on an empty folder, five studies without a network, backup and restore, migration, licences. Every line must say PASS.

## What a result is not

The studies are checked against textbooks, public networks and other programs; `phase-3-evidence.md` says how. That does not replace the
judgment of the engineer who signs. Where a standard is not owned, the result says which edition or book was used.
