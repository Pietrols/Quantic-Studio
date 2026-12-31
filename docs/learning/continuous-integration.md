# Continuous integration: keeping each change checkable

Continuous integration (CI) runs the same checks on a fresh machine each time someone
pushes commits, and at no other time. A passing run means those
checks passed for that commit. It does not mean every engineering result is correct,
and it does not replace the independent verifier required by this project.

## A reproducible starting point

A developer's computer can hide missing files or dependencies. GitHub Actions checks
out the repository and installs Python 3.12 with uv. `uv sync --all-packages --locked`
uses the committed dependency lock and fails if that lock needs updating. The
all-packages option includes workspace members once their manifests are enabled.

The workflow then runs repository guards, Ruff and pytest. Ruff catches common Python
mistakes without running the program. Pytest executes examples of expected behaviour.
Neither is a numerical reference: a solver will still need independently sourced cases,
units, tolerances and provenance in its own WP.

Think of the result as a conjunction of requirements:

    CI passes = dependencies resolve AND style checks pass AND tests pass
                AND repository guards pass AND available plan checks pass

One false condition makes the run fail. We keep the remaining diagnostic steps running
after a failure, so one bad punctuation mark does not hide an import-boundary defect.
We do not convert failed tests, or an empty test suite, into a passing run.

## Why check only tracked files?

Git's tracked-file list describes the material a commit can deliver. Local scratch files,
virtual environments and downloaded packages should not determine whether our source
meets the repository rules. This distinction fixes the problem seen in WP-0.1, where
a recursive punctuation scan accidentally inspected installed dependencies.

The text guard reports a filename and line for U+2014. It reads UTF-8 bytes and treats
NUL-containing data as binary. The reference guard rejects tracked PDF, EPUB and DJVU
files outside `docs/assets/`, even if someone force-adds an ignored file. This catches
an accidental commit of a private book; the allowlist still does not grant permission
to publish someone else's material.

## Dependency rules are a directed graph

Treat each package as a vertex. An import from package A to package B creates the
edge A -> B. Core must have no outgoing edges to other internal packages. A domain
may have an edge to core, but not to another domain. The CLI and report packages may
coordinate domains. For example:

    qe_cli -> qe_power -> qe_core
    qe_report -> qe_power

The forbidden edge `qe_core -> qe_power` reverses the intended direction and makes
shared infrastructure depend on one study type. If domains import each other, changing
one study can unexpectedly affect another. Engine imports belong in adapters so an
engine can be replaced without rewriting the rest of the package.

The Python guard parses import syntax using the standard library AST, without importing
or running the inspected module. It also checks literal dynamic imports. Computed
module names, aliases for dynamic loaders and unusual TypeScript syntax remain review
concerns; static inspection is not a security sandbox. The current engine list covers
pandapower, selected for Phase 0, and must grow when adapters are added.

## Proving a guard rejects mistakes

A test that only sees correct input cannot show that a guard catches its target defect.
Our unit tests build temporary Git repositories, stage both valid and invalid files,
and check the exit status and diagnostic path. The WP's acceptance test also uses a
disposable PR with three synthetic defects: forbidden punctuation, a core import of
a domain, and a root-level file named `book.pdf`. That file is plain synthetic text,
not a real book. Each intended CI step must fail, then pass after the fixtures are
removed. The test PR is closed without merging.

The implementation PR remains available for Lane A to inspect and rerun. Codex can run
its implementation tests but cannot independently verify its own WP or mark it Done.

## When does a run start?

A trigger is the event that starts a workflow. Both of ours, CI and Web, have one: `push`.

    push of commit c to branch b -> one CI run and one Web run for c

There is no `schedule` (a clock starts it), no `issue_comment` (a comment starts it) and no
`pull_request` trigger. Leaving out `pull_request` also avoids double work: with both triggers,
one push to a branch with an open pull request starts every check twice. The pull request still
shows the results, because GitHub attaches them to the commit, not to the event.

A pull request run tests the branch merged with main; a push run tests the branch as it is. So
bring main into a branch before merging it, otherwise two changes that each pass alone can fail
together. The push to main after the merge is the last check.

`concurrency` stops an older run when a newer push to the same branch arrives.

## What the first push run taught us

The first run on push failed twice while every check passed on the development machine.

1. Three contract tests read old commits with `git show`. The runner had fetched only the newest
   commit, so the history was missing. `fetch-depth: 0` asks for all of it.
2. A browser test waited for a report download that opened in a new tab. On the slower runner the
   download had already happened when the test began to listen. The test now starts listening before
   the click, and it opens the file and reads it.

The general rule: start waiting for an event before you cause it. And a test that may skip its own
check, as that one could, proves nothing on the days it skips.

## Two jobs, two questions

The job `checks` asks whether the code is right. The job `work package paths` asks whether the
branch changed only the files its work package owns. A branch that mixes work packages fails the
second job, and that says nothing about the tests.

## Tests side by side

The suite outgrew one process: 14 to 20 minutes, with a limit of 20. Two branches were stopped on 31 December 2026 although their code
was right. A longer limit only moves the problem, so the tests now share the cores of the runner (`pytest -n auto`).

With total work `W`, `p` cores and the longest piece that cannot be split `L`, the time is at least

$$T \ge \max\left(\frac{W}{p},\ L\right)$$

Here a piece is one test file (`--dist loadfile`), because the tests of a file share prepared data, for example a solved year of
sunshine. Splitting a file would prepare that data again in every process. So more cores stop helping once the slowest file decides, and
then that file has to be split. `--durations=15` prints the slowest tests in every run, so we see it coming.

Tests that run side by side must not depend on each other: no shared file, no fixed port, no order. That is a useful property anyway. A
test that passes only after another one hides a defect.

`uv run pytest` on your own computer still uses one process. Add `-n auto` to use all cores.

To reproduce the checks locally, see [the CI command guide](../../tools/ci/README.md).
Workflow setup follows the [uv GitHub Actions guide](https://docs.astral.sh/uv/guides/integration/github/).
