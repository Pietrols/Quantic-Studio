wp: Phase 4 (revised plan, docs/plan/PHASE-4-SOLAR.md)
model: Claude
event: completed
commit: 3edcdb5
date: 2026-12-30
summary: Weather and equipment import, operation of a mine with outages, battery, generator and money, API, exports, the solar screens of the workbench and the link to the load flow. Two faults were found by the new tests and removed, a current grid that was too coarse for deep shade and a weather check that used the saved site instead of the one on screen.
evidence: 134 Python tests of the solar parts, 112 web unit tests, 4 browser journeys. The layout DXF was read by an independent CAD library without errors. PVGIS was tested with recorded forms only, because the build machine has no way to it.
