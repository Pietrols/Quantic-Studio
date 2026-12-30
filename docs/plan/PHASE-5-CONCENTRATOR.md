# Phase 5 extension | Process instrumentation and concentrator workbench

Proposed 30 December 2026 in response to Peter's request for a large drag-and-drop concentrator plant with connected nodes, plant-wide SCADA and equipment-specific configuration and performance monitoring. This extends Phase 5 by eleven WPs (5.38-5.48). Reworked the same day after product-owner review: the shared graph, canvas, streams and PID are built early (M5.2 and M5.3), one flotation bank follows (M5.5), then the connected plant (M5.6). No implementation or standards certification is implied.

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

### First flotation model: bank level

The first flotation deliverable (5.44) is level control of cells in series, because it needs only volumes, valves and a controller. For cell i:

- Level balance: `A_i * dy_i/dt = Q_in,i - Q_out,i`
- Flow through the level valve: `Q_out,i = K * Cv(u_i) * sqrt(y_i - y_(i+1) + h_i)`
- Coupling: `Q_in,(i+1) = Q_out,i`, so a disturbance in one cell travels down the bank

Here `y` is pulp level, `A` cell area, `u` valve signal, `Cv` valve coefficient, `h` the height difference between neighbouring cells and `K` a constant that carries units and slurry density. The form follows Jamsa-Jounela et al. (2003) in the register below. The single-tank form of the level balance agrees with Gupta and Yan (2006), eq. 18.51, p. 645. The flotation paper, as read, does not give numeric controller gains, valve coefficients or cell areas, so the public example uses authored synthetic values and says so.

Independent checks: the steady state solved by hand, a separately written integration of the same equations, timestep refinement and slurry volume closure. The laboratory bank in the 2023 Brunel record gives gains and delays that could become a published comparison. Resolve one point first: its printed process gain, 0.001018 cm/s per L/min, is about 18 times smaller than 0.0185 cm/s per L/min, which follows from its 300 x 300 mm cells (1000/60/900). Do not use it as an expected value until that is explained.

Version control-loop semantics including discrete PID/PI, manual/auto, actuator saturation, anti-windup, control direction, bumpless transfer and bad-quality handling. Accepted configurations must define sample period and behavior explicitly. Cascade/ratio loops are optional supported compositions with independent hand-worked tests. No automatic safety tuning, no physical setpoint recommendations and no SIL claim.

## Concentrator demonstration

A deliberately synthetic plant: feed bin/weigh feeder -> crushing or grinding abstraction -> sump/pump -> classification with recycle -> conditioning and reagent dosing -> rougher/scavenger/cleaner flotation -> concentrate and tailings boundaries; include a selected thickener and water return only when modeled. Flowsheets vary by ore and site; the example represents no particular mine. The layout is not a design recommendation.

1. Start from an empty plant, create areas, drag equipment and instruments, connect typed ports, and validate unresolved links. Open a loop sheet from a transmitter.
2. Simulate one local level loop, then an entire bank (both M5.5) and finally the connected plant (M5.6), with declared input boundary values and source-backed models. Open a cell faceplate and change a **virtual** setpoint; inspect PV, SP, command and feedback over logical time.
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
| Jamsa-Jounela, Dietrich, Halmevaara and Tiili (2003), Control Engineering Practice 11, 73-81 | Level balance and valve relation for cells in series; PI and feed-forward comparison | [Aalto accepted manuscript](https://acris.aalto.fi/ws/portalfiles/portal/6354117/control_of_pulp_levels_in_flotation_cells.pdf). Copyright; research and educational copying only, so cite the method and copy no text, figures or tables |
| Gupta and Yan (2006), Introduction to Mineral Processing Design and Operation, first edition | Hydrocyclones (section 12.7), thickeners (13.3), flotation kinetics (16.4), material balance (17.3) and control of level, thickeners and cyclones (18.9) | Private library id `gupta-2006-mineral-processing-design`. Reference use only; its text has recognition errors in equations, so check the page image |
| Level control of a three-cell laboratory flotation bank (2023), doi 10.1016/j.mex.2023.102081 | Integrating-process model with delay, PI tuning and feed-forward values; gain to be reconciled first | [Brunel record](https://bura.brunel.ac.uk/bitstream/2438/28888/1/FullText.pdf), CC BY 4.0 |

Additional research tasks: plant or laboratory data that may be used to calibrate classification and separation models; documented device characteristics for instrumentation and virtual communication; model calibration rights; industrial cybersecurity and safe segregation for simulation, plus the relevant standards if later live deployment is approved.

## Acceptance and scope

M5.5 and M5.6 are proposed mandatory milestones. Grade and recovery are not: they stay unavailable until calibrated, authorised data exist, and they block neither milestone. Complete independent tests at unit/loop/area/plant scale, real browser journeys and public synthetic evidence pack. Performance targets must be set after measurement, proving navigation, simulation and trace pagination at a declared tag/equipment scale. No field deployment, validated safety instrumented system, proprietary DCS clone or certified process design. Full standards compliance remains unclaimed until independently verified.
