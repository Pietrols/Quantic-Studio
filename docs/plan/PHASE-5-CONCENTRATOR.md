# Phase 5 extension | Process instrumentation and concentrator workbench

Proposed 30 December 2026 in response to Peter's request for a large drag-and-drop concentrator plant with connected nodes, plant-wide SCADA and equipment-specific configuration and performance monitoring. This extends Phase 5 by ten WPs (5.38-5.47, milestone M5.P). No implementation or standards certification is implied.

## Product intent

One original engineering workspace supports a plant hierarchy (site, area, unit, equipment, instrument, loop, device). A Copperbelt copper concentrator is the flagship synthetic example. It is not a reproduction of an actual mine design or a vendor DCS. Build a common process graph first so the PFD, P&ID, PLC, HMI/SCADA, equipment schedule, loop sheet and power mapping are consistent. No arbitrary plant control or physical network connection.

### Plant engineering views

- Full-screen drawing canvas with pan, zoom, overview map, collapse/expand area, search, multi-sheet navigation, connection routing, selection, undo/redo, grid and direct properties panel. Original scalable symbols and reusable revisioned equipment types. Drag/drop from libraries; keyboard placement and connection are equivalent paths. Node positions, wire labels and display choices are presentation, not physical changes.
- Distinguish material pipes/conveyors, utilities (water, air, reagent), electrical supply references, and digital/analog/communication signal links. Typed ports, directions, units and compositions; no silent conversion or dangling connection. Explicit junctions, terminal points, recycles and reference boundaries. Physical topology and displayed topology are separately versioned.
- PFD shows streams, material flow, inventory and optional grade/solids where qualified. P&ID shows equipment, instruments and control signal links, using an original symbol library aligned to documented conventions after review. Loop sheets trace a specific instrument through terminal, channel, controller and final element. Linked asset IDs enable click-through to the PLC routine, alarm, trend and equipment configuration.
- SCADA hierarchy: plant overview, area displays, equipment details, diagnostic displays and trends. Operator graphics use restrained neutral backgrounds, clear abnormal-state cues, text and quality badges. Keep Quantic Aero chrome separate from the high-contrast process canvas. Simulation mode must always be visible.
- Engineering mode edits validated configuration, device ranges, units, initial states, models, loop bindings and parameters on a draft; simulation/operator mode submits only declared virtual commands and setpoint changes through the controller. Never change a historical run or send a command to a physical PLC. Rebuild/restart or controlled simulated update policy is explicit.

### Equipment and instrument library

| Family | Initial example components and measurements |
| --- | --- |
| Ore handling | Feed bin, weigh feeder, conveyor, crusher abstraction, belt scale, speed, blockage, vibration and bearing temperature signals |
| Comminution and classification | Mill abstraction, sump, slurry pump, hydrocyclone, mill power, motor current, slurry flow/density, pressure, particle-size input or qualified model |
| Conditioning | Tanks, mixers, dosing pumps, reagent/water streams, pH, level, flow, temperature and supplied chemistry inputs |
| Flotation | Rougher, scavenger, cleaner, cells/banks, aeration, level valves, agitation, air/slurry flow, level, pH and optional measured froth/grade channels |
| Dewatering | Thickener abstraction, filters where supported, concentrate/tailings boundaries, water return, flow, level, density and torque/power input channels |
| Generic instrumentation | Transmitters for level/pressure/flow/temperature/density/pH, limit switches, proximity, vibration, valve/position feedback, motor/VFD, terminal/junction/I/O representations and simulated device states |

Library entries specify model fidelity, admissible input range, physical units, revision, parameters, citation, and actual support for calculations. A component can exist as a drawing-only symbol, a signal-driven accessory or a dynamic model; users see which. No fabricated equipment performance, chemistry or proprietary vendor data.

### Example faceplate: flotation cell

Illustrative internal equipment ID FL-201, not a standard-mandated tag or plant operating recommendation.

| Tab | Data and actions |
| --- | --- |
| Overview | Simulated operating state, feed/discharge, measured level and air, control mode, sensor/actuator health, quality indicators and model fidelity |
| Parameters | Vessel geometry, initial inventory, declared operating bounds, air/valve behaviour, selected process model, source and revision; editable only within validated simulation configuration |
| Control | Linked level and airflow loop IDs; virtual process value (PV), setpoint (SP), controller output, mode, bounded requested changes and actual actuator state |
| Performance | Time-aligned flow, inventory, measured/simulated level, airflow, power if mapped; separation, grade and recovery only with validated model data |
| Trends / alarms | Recorded traces, quality gaps, active/acknowledged alarms, event attribution, links to source tags and relevant logic |
| Connections / documents | Material inlet/outlet, utilities, measurement and command channels; loop sheet, instrument index, data sources and test history |

The same faceplate pattern works for a pressure transmitter, isolation/control valve, slurry pump, drive, mill and thickener with type-specific fields. Actual measurements, supplied synthetic signals, derived results and unknown values use different labels. All parameter values in demos are synthetic scenario inputs or individually sourced; no recommended plant setpoints are embedded.

## Runtime and process models

Use a graph of typed equipment instances and streams, compiled to an explicit simulation model. Track material quantity and composition (water, solids and selected species as justified), accumulation, units, mass balance residual and explicit boundary flows. A drawn connection alone does not imply physical transport. Define control execution, process integration, input sampling, actuator response and historian/alarm timestamps, including how logical steps exchange values. Closed-loop behaviour must arise from calculations and controller logic, not decorative animations.

Start with mass-balance/inventory models and authored synthetic transfer characteristics; add calibrated component-specific equations only when readable sources, parameters, and independent test cases are available. For example, level dynamics follow inventory change between defined flows and vessel geometry. Grinding/classification and flotation separation are not solved from a generic animation or a timer. Flotation recovery/grade and comminution throughput are unavailable without appropriate validated models and inputs. Detect divergence, nonphysical states and inconsistent recycles; preserve diagnostic and partial run status. Never fabricate acceptable engineering results.

Version control-loop semantics including discrete PID/PI, manual/auto, actuator saturation, anti-windup, control direction, bumpless transfer and bad-quality handling. Accepted configurations must define sample period and behavior explicitly. Cascade/ratio loops are optional supported compositions with independent hand-worked tests. No automatic safety tuning, no physical setpoint recommendations and no SIL claim.

## Concentrator demonstration

A deliberately synthetic plant: feed bin/weigh feeder -> crushing or grinding abstraction -> sump/pump -> classification with recycle -> conditioning and reagent dosing -> rougher/scavenger/cleaner flotation -> concentrate and tailings boundaries; include a selected thickener and water return only when modeled. Flowsheets vary by ore and site; the example represents no particular mine. The layout is not a design recommendation.

1. Start from an empty plant, create areas, drag equipment and instruments, connect typed ports, and validate unresolved links. Open a loop sheet from a transmitter.
2. Simulate one local level loop, then an entire bank and finally the connected plant, with declared input boundary values and source-backed models. Open a cell faceplate and change a **virtual** setpoint; inspect PV, SP, command and feedback over logical time.
3. Inject a synthetic feed disturbance, degraded instrument measurement and actuator constraint. Look at the plant overview, navigate to the affected area, inspect the alarm and trace the responsible loop and equipment. Compare baseline and disturbed runs with explicit coverage.
4. Export PFD/P&ID representations from supported symbols, instrument index, I/O list, per-loop wiring schedule, tag and alarm list, scenario/trace and balance report. Show unresolved assumptions and model fidelity; do not represent output as a certified drawing, plant design or commissioning record for real equipment.
5. Verify a second engineer can reopen the model, reproduce the same run and obtain the same engineering results; view/layout edits do not invalidate simulation while physical edits clearly mark the previous run stale.

## Industry guidance and evidence register

Public official scope summaries reviewed 30 December 2026; full normative content not acquired. The following are research targets, not statements of compliance or direct sources of copied symbols or code. Review exact applicable edition, licence and readable clauses before implementation. Original designs and public/reference-authorized fixtures only.

| Reference | Intended use | Public source |
| --- | --- | --- |
| ANSI/ISA-5.1-2024 | Instrumentation identification and drawing conventions | [ISA announcement](https://www.isa.org/article/ansi-isa-5-1-2024-and-new-accompanying-technical-reports-published-isa-standards-news-csv-026) |
| ISA-5.4-1991 | Instrument-specific loop documentation | [ISA scope](https://www.isa.org/standard/isa-5-4) |
| ISA-101.01-2015 | Process HMI design and lifecycle guidance | [ISA scope](https://www.isa.org/standard/isa-101-01) |
| ISA-18.2-2016 | Alarm management and lifecycle | [ISA scope](https://www.isa.org/standard/isa-18-2) |
| IEC 61131-3:2025 | Language semantics, ST/LD/FBD and SFC structuring | [IEC catalogue](https://webstore.iec.ch/en/publication/68533) |
| Metso flotation control public article | Evidence for instrumentation and control variable selection: slurry level, air, pH, reagent and slurry flow; not equations, equipment IP or validated process model | [Public industry explanation](https://www.metso.com/insights/blog/mining-and-metals/your-path-to-optimized-flotation-control/) |

Additional research tasks: open or authorized mineral-processing textbooks and data for conservation, classification and separation models; documented device characteristics for instrumentation and virtual communication; model calibration rights; industrial cybersecurity and safe segregation for simulation, plus the relevant standards if later live deployment is approved.

## Acceptance and scope

M5.P is a proposed mandatory milestone before full plant-wide HMI. Existing 38 WPs remain; add 5.38-5.47 and connect them to M5.4/M5.5/M5.6 in the main proposal. Complete independent tests at unit/loop/area/plant scale, real browser journeys and public synthetic evidence pack. Performance targets must be set after measurement, proving navigation, simulation and trace pagination at a declared tag/equipment scale. No field deployment, validated safety instrumented system, proprietary DCS clone or certified process design. Full standards compliance remains unclaimed until independently verified.
