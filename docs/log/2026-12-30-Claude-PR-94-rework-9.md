wp: Phase 4 (revised plan, docs/plan/PHASE-4-SOLAR.md)
model: Claude
event: completed
commit: none
date: 2026-12-30
summary: Rework for the ninth Codex review of PR 94. A result keeps the place, design temperatures and weather of its run, and a report of an old result reads them there. The search for the best plane covers every tilt from 0 to 90 degrees and every direction.
evidence: test_change_makes_results_old moves the site before it exports the old result; test_best_plane_far_from_the_equator compares with every whole degree of tilt at 60 degrees north and south.
