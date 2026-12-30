wp: Phase 4 (revised plan, docs/plan/PHASE-4-SOLAR.md)
model: Claude
event: completed
commit: none
date: 2026-12-30
summary: Rework for the twelfth Codex review of PR 94. Shadows of several rows on one module are united and no longer replaced by the larger one, and no cell counts as less shaded than the mean of its part. A generator that only gives the voltage burns its idle fuel.
evidence: test_shadows_of_two_rows_side_by_side against 576 single rays for each module and direction (it fails with the old code), and one more case in test_generator_gives_the_voltage_for_the_battery.
