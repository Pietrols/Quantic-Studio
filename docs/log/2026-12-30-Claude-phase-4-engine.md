wp: Phase 4 (plan under revision)
model: Claude
event: changed-design
commit: none
date: 2026-12-30
summary: First stage of the Phase 4 rebuild. A new solar plant engine in qe_pv lays out modules, finds shadows, builds strings, solves them with bypass diodes and inverter limits, and books every loss on one ledger. It replaces the stand-alone app of PR 91, whose engine scaled one module.
evidence: 50 tests in packages/py/qe_pv/tests/plant. Independent references are single-ray tracing, hand-written diode circuits, a hand calculation of a whole plant over twelve days, Hottel view factors and pvlib endless rows. The ray test found and removed one fault of the new engine, mirrored east-west rows that shared one shadow.
