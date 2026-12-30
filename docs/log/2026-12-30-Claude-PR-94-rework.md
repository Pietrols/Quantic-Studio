wp: Phase 4 (revised plan, docs/plan/PHASE-4-SOLAR.md)
model: Claude
event: completed
commit: none
date: 2026-12-30
summary: Rework for the Codex review of PR 94. The loss by differences between modules takes light, heat and weights from the study instead of assumed ones. The operation belongs to the year of the study and to the same power as the meter column. The generator for the load flow is the net power of the plant. Results show at once when their inputs change. Each result stores the calculation of one interval with equations, numbers and sources. The ownership finding needs a plan entry on main and waits for Peter.
evidence: New tests in test_plant_strings.py, test_plant_operation.py, test_api_solar.py and solar.test.tsx, and a browser journey that edits, saves and undoes.
