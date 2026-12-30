wp: Phase 4 (revised plan, docs/plan/PHASE-4-SOLAR.md)
model: Claude
event: completed
commit: none
date: 2026-12-30
summary: Rework for the fifth Codex review of PR 94. A value of a series that breaks an electrical limit becomes a row with its reason and no numbers. A layout, a result or a weather check that arrives after its inputs changed is dropped.
evidence: test_a_value_that_breaks_a_limit_is_no_candidate, compared value by value with the single study, and a test of the browser store that replays edit and undo while an answer is on its way.
