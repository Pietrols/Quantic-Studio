wp: Phase 4 (revised plan, docs/plan/PHASE-4-SOLAR.md)
model: Claude
event: completed
commit: none
date: 2026-12-30
summary: Rework for the eleventh Codex review of PR 94. Only modules that are there throw shadows. Rows with holes, rows cut by the largest number of modules, and modules left out for shade no longer count as closed rectangles. In an outage a battery that cannot form a voltage helps as soon as the generator runs.
evidence: test_modules_that_are_not_there_throw_no_shadow (single rays at every module that stays, three rackings, with a check that whole rows would give another answer) and test_generator_gives_the_voltage_for_the_battery.
