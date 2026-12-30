wp: Phase 4 (revised plan, docs/plan/PHASE-4-SOLAR.md)
model: Claude
event: completed
commit: none
date: 2026-12-30
summary: Rework for the second Codex review of PR 94. Inverter inputs are shared so that strongly unequal groups always fit. A series of values shows when the inputs of its study have changed, and then makes no design. The power of a generator beside the grid is accounted for completely: it replaces import and battery, charges, leaves to the grid, or is burnt.
evidence: New tests in test_plant_strings.py (unequal groups against the smallest possible load of the fullest input) and test_plant_operation.py (power balance of 5,760 intervals of 120 chance plants), and the browser journey of the series.
