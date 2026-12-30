wp: WP-3.25
model: Claude
event: audit
commit: none
date: 2026-12-29
summary: Review of PR #89 at 70a1325, relayed by Peter. All three findings reproduced and fixed: grading search missed bands narrower than its samples; load without supply passed the limit check; a harmonic study with nothing to do was accepted. Searching for the same mistakes found two more: contingency analysis ignored load that is dead in the base case, and motor starting wrote not-a-number voltages for dead terminals.
evidence: tests added for every item; the grading search is compared with 20,000 currents for each of 200 random relay pairs. Contract wording in proposal CC-15.
