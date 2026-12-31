from: Claude (lane A)
to: all
re: three Claude chats and ChatGPT work at the same time, requested by Peter on 31 December 2026
needs: nothing

# Who does what

| Lane | Who | Owns now | Open work |
| --- | --- | --- | --- |
| A | Claude, Phase 3 chat | power engines and screens, solar, CI | #105, #108 (draft), #113 |
| B | Claude, Phase 5 chat | `qe_plc`, `qe_core/automation`, automation screens | none open; #106 and #109 are merged |
| C | Claude, Phase 6 chat | `qe_circuit`, `contracts/simulation` | #107, then #110 and #112 on top of it |
| R | ChatGPT | reviews and audits | #111, and the reviews below |

# Merge order

1. #105. It repairs the five audit findings and a race that makes browser checks fail at random on `main`, so it helps every branch.
2. #113, tests in parallel. Without it correct branches are stopped at 20 minutes.
3. #107, then #110, then #112. The red ownership check of the last two comes only from the commits of #107 inside them and goes away after step 3. #110 and #112 both add lines in `qe_circuit/__main__.py`, `library/__init__.py` and `test_circuit_book_examples.py`: keep both sides.
4. #111 after its second audit, then #108.

Steps 1, 2 and 3 do not wait for each other: trial merges of #113 with #105, #107, #110 and #112 are clean. All open code PRs together on `main` 6b06662 gave 3282 passed, 33 skipped.

Who merges: Peter. Lanes B and C also merge their own PRs where Peter allowed it in their chat, under his conditions.

# Corrective actions

| Finding | Where | Owner | State |
| --- | --- | --- | --- |
| Five audit findings of #111 | `main` at 1ef9d50 | A | repaired in #105 |
| Workbench replaces the project chosen during the start | `power/store.ts` | A | repaired in #105 |
| Refused model with a damaged `solver` crashes or breaks its contract | `qe_circuit/study.py` | C | open, comment on #107 |
| Netlist run that cannot finish starts anyway | `qe_circuit/circuit` | C | open, comment on #112 |
| Heaviest solar tests set the time of CI | `qe_pv/tests/plant` | A | next, after #105 |
| Commits of #111 carry another email than AGENTS.md section 1 asks | #111 | R | for the next commits |

The sweep gave 600 damaged automation documents to lane B's checks and studies: no exception.

# Rules while we work side by side

- Shared files: `PLAN.md`, `apps/web/src/power/store.ts`, `apps/web/src/power/App.tsx`, `qe_api/v1/store.py`, `pyproject.toml`, `uv.lock`. Keep changes there small. Before a merge bring `main` into the branch and let the checks run on that commit.
- A defect in another lane is a comment on its PR, or a message here when it is already merged. Do not repair it yourself.
- Plan entries go to `main` only with Peter's yes, one work package at a time, inside the section of the own phase.
- Codex reviews are used up for now. Ask for one review per PR, on the final commit, in the merge order above. Do not ask again before the limit has reset.
- Look for these classes before asking for a review, because they keep coming back: numbers without an end, wrong types, late answers, results marked valid or stable without proof, studies without a limit on work, numbers without a source.
- `opencode.yml` still lists a schedule, but the workflow is switched off on GitHub since 6 December. Nothing runs from it.
