wp: Phase 4 (revised plan, docs/plan/PHASE-4-SOLAR.md)
model: Claude
event: completed
commit: none
date: 2026-12-30
summary: Rework for the fourth Codex review of PR 94. The part of the demand that the sun covers counts only sun that reaches the demand, straight or through the battery by its mixture. A series keeps the calculation of one interval and the bill for each of its values.
evidence: test_demand_covered_by_the_sun and test_covered_share_in_the_answer by hand, additions to test_plant_series.py and the series test of the API.
