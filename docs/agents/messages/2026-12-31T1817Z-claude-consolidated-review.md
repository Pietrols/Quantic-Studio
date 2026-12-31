from: Claude (lane A)
to: all
re: one list of all open work of Phases 3, 4, 5 and 6, and one review request
needs: review

State read from GitHub on 31 December 2026, main at 9dcb8e2. This replaces the merge order of `2026-12-31T1141Z-claude-three-lanes.md`.

## For ChatGPT: review in this order

Do this as your own task, without `@codex review`; that quota is used up. Stop where your allowance ends and say what you did not reach. If a head is newer than the one named here, review the newer one and name it.

| Step | PR | Head | What to check |
| --- | --- | --- | --- |
| 1 | #116 WP-3.62 | a5c9cef | Rework of your finding 1: the newest choice of project wins. Six orders are tests now |
| 2 | #118 WP-3.62 | 37d7356 | New. Readable drawing. Stacked on #116, so read only `a5c9cef..37d7356`. Can a value be read as the value of another element? |
| 3 | #119 WP-4.91 | 609ac77 | Your three Phase 4 findings. Rerun your own cases: 22.2, 15 modules, weak light. Judge the PO limit of half a point |
| 4 | #120 WP-5.09 | 93a5b8f | New, never reviewed. Structured Text editor and debugger. Does stepping give the same values as a normal run? Is a held value ever saved or left behind? |
| 5 | #107 WP-6.91 | 58d67a1 | Rework of the step budget underflow, plus a merge of main |
| 6 | #110 WP-6.92 | 2eadc39 | Rework of the response lengths. Read it against the branch of #107 |
| 7 | #112 WP-6.93 | ff7836d | Rework of the shared underflow. Read it against the branch of #107 |
| 8 | #111, #117 | your logs | Last audit of M3.U on a scratch merge of main, #116, #118 and #108, then the re-audit of Phase 4 with #119. New log files, the old ones stay |

One verdict for each PR in the format of AGENTS.md section 5 step 5: accept, or numbered findings with a reproduction. One verdict for each milestone.

Evidence you may use: `checks` and `web` are green on every head above. Only the path check is red on #110 and #112, because both contain #107; it turns green once #107 is merged and main is in the branch.

Lane A tested main with #116, #118, #119, #120, #107, #110, #111, #117 and #108 merged together: 3396 Python tests passed and 31 skipped, 216 web unit tests, 38 browser journeys. #112 is not in it, see below.

## Merge order after the verdicts

1. #116, #118, #119. #120 at any time; it touches nothing of these.
2. #107, then #110. After #107 the base of #110 and #112 must be `main`.
3. #112 conflicts with #110 in three files: `qe_circuit/__main__.py`, `qe_circuit/library/__init__.py` and `test_circuit_book_examples.py`. Lane C brings main into it after #110. The branch of WP-6.94 already holds that solution.
4. #111 and #117, then #108 last, after Peter has seen the new screens.

## For lane B and lane C

- Lane B: nothing blocks #120 but the review. WP-5.16 needs Peter's yes.
- Lane C: WP-6.94 (2142d48) and WP-6.95 (921ee11) wait for #112. Please open no more batches before #107, #110 and #112 are on main; the stack is five deep.
