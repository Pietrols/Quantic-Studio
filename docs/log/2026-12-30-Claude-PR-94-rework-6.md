wp: Phase 4 (revised plan, docs/plan/PHASE-4-SOLAR.md)
model: Claude
event: completed
commit: none
date: 2026-12-30
summary: Rework for the sixth Codex review of PR 94. The stored calculation follows the string with the most light, not the first one, which can lie in the dark. An imported diode curve is dropped when the numbers that it stands for are changed on the screen, and the engine warns when a stored curve and its data do not agree.
evidence: test_the_followed_string_has_light, test_a_curve_that_does_not_belong_to_its_data, and a test of the browser model.
