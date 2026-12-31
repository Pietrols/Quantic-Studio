# Phase 6 | Circuits and control

Proposal for Peter Kabamba, 30 December 2026. Revised 31 December 2026: engine and screen work separated, and section 5 now lays out what can be built independently while Phases 3 and 4 are confirmed. All 55 proposed work packages are not started. Nothing here is authorised for building until Peter approves it into PLAN.md.

**Product outcome:** an engineer can draw a control system or an electronic circuit, simulate it, measure it with virtual instruments, design and tune a controller, drive a motor through a switching converter, and run real microcontroller firmware against the circuit, all in one project with the working shown.

**Reference products:** MATLAB, Simulink and Simscape Electrical for control and physical systems; Proteus for circuits and microcontrollers (roadmap section 6 and decision D17). LTspice, PLECS and PSIM are secondary study material.

**First usable delivery:** M6.1, a servo position loop drawn from an empty sheet, simulated, measured on a scope, saved and replayed.

## 1. Where we start from

| What exists | Where | What Phase 6 does with it |
| --- | --- | --- |
| Simulink and peer-product dossiers from WP-2.27, with open gaps SG1-SG8 and CG1-CG9 | `docs/research/circuit/` | 6.00 gives every gap an owner |
| MATLAB and Proteus studies, including an original simulation kernel specification with an acceptance suite | Private library, research section | Guides the design. We write our own code from the mathematics |
| Textbooks with readable text: circuit simulation (Najm, Pillage, Vlach), control (Ogata, Astrom, Franklin), power electronics (Mohan, Rashid), drives (Krause, Bose), electronics (Sedra), embedded (Valvano, Yiu) | Private library | Milestone checks, section 6 |
| Typed intermediate representation with a full check before running (WP-5.02) | `qe_plc/ir` | Same pattern for simulation models |
| Background jobs and `ResultStore` | `qe_api`, `qe_core` | 6.04 adds simulation after WP-5.03 opens dispatch to other suites |
| Small canvas package; larger editor tied to power elements | `packages/ts/canvas`, `apps/web/src/power` | Needs the shared canvas of WP-5.39 |
| Phase 4 solar plants, merged on 30 and 31 December 2026 (PR #103 and #102) | API jobs, results, `apps/web` | The merge that WP-5.03 and WP-5.04 waited for has happened |
| No circuit, signal or microcontroller engine | none | Built here |

### Speed measured before planning

Decision D14 keeps engines in Python until a bottleneck is proven. Three throwaway prototypes on a two-core machine with Python 3.13 (30 December 2026) show where the limits are. They are not product code.

| Prototype | Result | Consequence |
| --- | --- | --- |
| Buck converter, 5 unknowns, ideal switches, 20 ms simulated at 0.25 us per step | 80,000 steps in 1.4 s, or 0.8 s when the solved matrix of each switch position is kept. Output 11.998 V against 12 V in theory; current ripple 3.016 A against 3.0 A | Python is enough for converters. Keep one solved matrix per switch position |
| Block diagram, 50 blocks, fourth-order Runge-Kutta | 23 us per step; 15 us when the model is turned into one function | Python is enough. Interpret first, generate later only if a real model needs it |
| Microcontroller core, 4 instructions, no peripherals | 6.8 million clock cycles per second, 42% of a 16 MHz Arduino Uno | Firmware runs slower than real time, and a full core will be slower again. Acceptable offline; the first candidate for Rust under D14 |

## 2. Main design decisions

1. **One suite, one package.** Package `qe_circuit`, the name that the boundary check already reserves for this suite, with layers `solver`, `signal`, `design`, `circuit`, `digital` and `mcu`. A controlled converter needs signals and circuit solved in the same step, and domain packages may not import each other (PLAN.md section 3.2), so the two cannot be separate packages. The power and PLC engines stay independent of it.
2. **Signals and wires are different things.** A signal line carries a value one way. An electrical wire shares a voltage and balances currents. The model stores two graphs, and only explicit sensors and sources join them. Drawing positions are stored separately and never change a result.
3. **Trial steps never leave a mark.** The solver may try a step and reject it. Discrete states, events and logged data change only when a step is accepted. Every engine layer obeys this from the first solver onward, because it cannot be added later without rewriting blocks.
4. **Order at the same instant is a written rule.** At one time point: locate the event, reset states, solve the algebraic part again, then sample, then commit all discrete updates together. The rule is versioned and visible in the trace.
5. **Fidelity is chosen by the user and shown on the result.** Averaged converter, ideal switch and semiconductor model answer different questions. A result says which one it used.
6. **Nothing is skipped.** Unknown block, missing model, floating node or unsupported SPICE card stops the run with its location.
7. **Two independent answers.** Our engines are checked against ngspice (separate process), python-control (BSD) and avr8js (MIT, Node), plus hand calculations. None of them becomes the product engine. Their answers are stored once as reference files with version and input, so CI needs no new program or workflow.
8. **Working shown (D11).** For a selected instant: the equations of the node or block, the numbers put in, and the result. Not a dump of every step.

## 3. Delivery sequence

| Milestone | WPs in build order | Exit demonstration |
| --- | --- | --- |
| M6.0 Foundation | 6.00-6.04 | A stored model compiles, a broken one is refused at the right block, and a run returns a waveform through API and CLI |
| M6.1 First control loop | 6.05-6.09 | Servo loop from empty sheet: draw, set K, run, read overshoot and peak time on the scope, save, reopen, replay |
| M6.2 Full signal simulation | 6.10-6.14, 6.50, 6.15 | Sampled PID with saturation and a relay disturbance gives the same trace as the PLC PID of WP-5.41 |
| M6.3 Control design | 6.16, 6.17, 6.51, 6.18-6.20, 6.52, 6.21 | Linearise the drawn loop, read margins, tune, send the gains back to the drawing and confirm on the simulation |
| M6.4 Analogue circuits | 6.22-6.28, 6.53 | 4-20 mA input stage: operating point, frequency response, transient, noise filter and tolerance spread |
| M6.5 Power electronics and drives | 6.29-6.34 | Variable speed pump drive with speed loop; direct-on-line start compared with the Phase 3 motor starting engine |
| M6.6 Digital and mixed circuits | 6.35-6.37, 6.54, 6.38 | Pulse counter: analogue pulse in, comparator, counter, display, viewed on a logic analyser |
| M6.7 Microcontrollers | 6.39-6.44 | An Arduino program reads a sensor and drives a motor in the drawn circuit, with breakpoints; the same HEX file runs on a real board |
| M6.8 Exchange and qualification | 6.45-6.49 | Import a SPICE netlist, link a PLC program to a drawn plant, replay all milestones on a clean install |

Reasoning for the order: control first (Peter's order is MATLAB, then Proteus), and it needs the smallest solver. Circuits reuse that solver. Converters need both. Firmware comes last because it needs digital pins, analogue levels and events all working.

## 4. Work packages

"Needs" uses WP-6.xx unless another phase is named. IDs are stable names; inside a milestone the table is in build order. 6.50 to 6.54 hold screens that were separated from their engines on 31 December 2026.

### M6.0 | Foundation

| WP | Needs | Deliverable and acceptance |
| --- | --- | --- |
| 6.00 | WP-2.27 | Research refresh and capability register: each SG and CG gap and each finding of the MATLAB and Proteus studies marked supported, limited, missing or deferred, with a target WP. Freeze the speed prototypes as a repeatable benchmark. |
| 6.01 | 00, contract approval | Simulation model v1: blocks, components, typed ports (signal, electrical, digital, rotational), parameters with units, hierarchy, sample times, solver settings and separate drawing. Contract number CC-24 is the next free one on 31 December 2026. Also creates the empty package `qe_circuit`, so the shared files are touched once. Reject joined ports of different kinds, duplicate IDs and unit mismatches. Moving a symbol leaves the model hash unchanged. |
| 6.02 | 01 | Model compiler: check, resolve types and rates, open up hierarchy, sort by direct dependence, find algebraic loops, lay out states. Output is versioned JSON with source locations, as in WP-5.02. Same model gives byte-identical output; a loop is reported with the names of its blocks. |
| 6.03 | 01 | Waveform store: chunked binary data with a JSON header, both values kept at a jump, and a reduced view for plotting that never hides a spike. Test a 2-million-point run, partial runs and corrupted chunks. |
| 6.04 | 02, 03, WP-5.03 | Simulation runs in the shared job system with progress, cancel, input hash and paged waveforms. All existing power and PLC API tests pass unchanged. |

### M6.1 | First control loop

| WP | Needs | Deliverable and acceptance |
| --- | --- | --- |
| 6.05 | 02 | Fixed-step solvers (Euler, Heun, fourth-order Runge-Kutta) with the trial and commit rule, and 12 blocks: constant, step, ramp, sine, sum, gain, product, integrator, transfer function, state space, saturation, scope. A terminal runner, `python -m qe_circuit run model.json`, writes the data, a plot and a page of working, so each engine package can be tried before the screens exist. Error falls at the expected order when the step is halved. |
| 6.06 | 02 | Parameters and expressions: a workspace of named values (`K = 12.5`) usable in any block field, with units, vectors and matrices. Own bounded parser, no code execution. Test unknown names, circular definitions and wrong dimensions. |
| 6.07 | 04, 06, WP-5.04, WP-5.39 | Block diagram editor on the shared canvas: library search, drag, connect, rotate, name, copy, undo, double-click dialog with JSON tab, errors marked on the block. Full keyboard use. |
| 6.08 | 03, 04, 06 | Scope and signal viewer: several axes, cursors, zoom, overshoot, rise, peak and settling time, comparison of two runs, CSV and image export. Readings match independent calculation from the raw data, not from the reduced view. |
| 6.09 | 05, 07, 08 | Servo loop slice from empty sheet to saved record in web, CLI and API, with a one-page report showing the working. Private check: Ogata, Example 5-2, page 236. |

### M6.2 | Full signal simulation

| WP | Needs | Deliverable and acceptance |
| --- | --- | --- |
| 6.10 | 05 | Variable-step solvers: explicit Runge-Kutta pair and an implicit method for stiff models, with tolerances per state. Compare with exact solutions and SciPy. Rejected steps leave no discrete change and no log entry. |
| 6.11 | 05 | Discrete and multirate systems: sample times as exact fractions, hold, unit delay, discrete integrator, filter and transfer function. Two rates that meet at one instant give the documented order. |
| 6.12 | 02, 10 | Algebraic loops solved with Newton iteration and reported residual. Cases: one solution, no solution, many solutions. No silent delay is inserted. |
| 6.13 | 10, 11 | Events: zero-crossing location, state reset, relay, switch, dead zone, hysteresis and friction. Bouncing ball and relay oscillator match exact event times; endless switching stops with an explanation. |
| 6.14 | 06, 11, 13 | Subsystems, user blocks with parameters, enabled and triggered subsystems, and library growth: lookup tables, transport delay, PID with anti-windup, logic, noise source with a fixed seed, function block using the expression language. |
| 6.50 | 07, 08, 14 | Screens for subsystems, user block dialogs and the larger library. Enter and leave a subsystem, promote a parameter, undo across levels. |
| 6.15 | 12, 14, WP-5.41 | Sampled PID slice compared sample by sample with the PLC PID, two engines written separately. Check anti-windup against Astrom and Hagglund, chapter 3. |

### M6.3 | Control design

| WP | Needs | Deliverable and acceptance |
| --- | --- | --- |
| 6.16 | 06 | Linear system objects: transfer function, zero-pole-gain and state space, continuous and discrete, series, parallel, feedback and conversions. Compare with python-control; warn on badly conditioned conversions. |
| 6.17 | 16 | Analysis numbers: step, impulse, poles and zeros, root locus, Bode, Nyquist and Nichols data, gain margin, phase margin and bandwidth. Test several crossovers and unstable open loops, where a single margin misleads. |
| 6.51 | 08, 17 | Analysis plots: Bode, Nyquist, Nichols, root locus and pole map with cursors, margins marked, and comparison of designs. |
| 6.18 | 12, 14, 16 | Operating point and linearisation of a drawn model between two chosen points. The linear model predicts a small step of the full model; blocks that cannot be linearised are named. |
| 6.19 | 17, 18 | Design methods: PID rules (Ziegler-Nichols, lambda, AMIGO), lead and lag, pole placement, LQR, observer and Kalman filter. Private check: Ogata, Example 12-2, page 840. Results are proposals to review, never written into the model without an explicit action. |
| 6.20 | 06, 19 | Bounded matrix language, familiar to MATLAB users: matrices, `tf`, `ss`, `feedback`, `step`, `bode`, `margin`, `place`, `lqr`, scripts, loops and functions. Interpreted by us with limits on time and memory; no files, network or Python access. Unsupported commands are named. Runs from the terminal first. |
| 6.52 | 19, 20, 50, 51 | Design screens: linearise between two chosen points, tuning panel with proposals to accept or reject, and the command window. |
| 6.21 | 52 | Design slice: linearise, tune, write back, simulate the full model including saturation, and compare designed with obtained margins and overshoot. |

### M6.4 | Analogue circuits

| WP | Needs | Deliverable and acceptance |
| --- | --- | --- |
| 6.22 | 02 | Linear circuit solver by modified nodal analysis: R, L, C, coupled inductors, independent and controlled sources, ideal op-amp. Operating point, DC sweep and AC. Floating nodes, voltage-source loops and missing ground are named in plain words. |
| 6.23 | 10, 22 | Transient analysis: trapezoidal and Gear methods, step control, source corners never stepped over, initial conditions. Check RC and RLC against exact answers, and show trapezoidal ringing and its cure (Najm, section 5.5, page 257). |
| 6.24 | 23 | Nonlinear devices: diode, Zener, BJT, MOSFET, op-amp with limits, temperature. Newton iteration with damping, gmin and source stepping. Compare with ngspice on the same netlist. Private checks: Sedra and Smith, 5th edition, Examples 4.3 and 5.4. |
| 6.25 | 07, 22 | Schematic editor: IEC and ANSI symbols, wires, junctions, net labels, buses, sheets, values such as `4k7`, reference numbering, electrical rule check, bill of materials. |
| 6.26 | 08, 24, 25 | Virtual instruments on the schematic: voltmeter, ammeter, oscilloscope, signal generator, Bode plotter, power meter. Meter loading is modelled and can be switched off. |
| 6.27 | 24 | SPICE netlist import and export for a listed subset, and a model library with source and rights for each part. Vendor models are loaded by the user, not shipped. Unsupported cards are listed. |
| 6.28 | 24 | Parameter sweep, tolerance (Monte Carlo) study, noise, Fourier and distortion analysis. |
| 6.53 | 26, 27, 28 | Circuit study screens: netlist import and export, part library, sweep and tolerance dialogs; then the 4-20 mA input stage slice with report. |

### M6.5 | Power electronics and drives

| WP | Needs | Deliverable and acceptance |
| --- | --- | --- |
| 6.29 | 14, 24 | Signals and circuit solved together: sensors, controlled sources and gate signals inside one trial step. Compare a closed loop with the same loop written as pure equations. |
| 6.30 | 13, 29 | Fast ideal-switch solver: exact switching instants, consistent diode states after each change, one solved matrix per switch position. Report impossible states such as a shorted source. |
| 6.31 | 30 | Converter library: diode and thyristor rectifiers, buck, boost, buck-boost, H-bridge, three-phase inverter, sine and space-vector PWM; each as switched and averaged model. Private checks: Mohan, Example 7-1 (page 176) and section 7-3. |
| 6.32 | 31 | Losses and temperature: conduction and switching energy from user tables, thermal network, heatsink sizing. Energy in equals energy out plus loss plus storage. |
| 6.33 | 13, 29 | Rotational ports and machines: DC, induction and permanent-magnet synchronous motors, shaft, gearbox, fan and pump loads. Check the free-acceleration shape in Krause, section 3.7. |
| 6.34 | 21, 32, 33, 53 | Drive slice: rectifier, inverter, induction motor and pump with V/f, then field-oriented control. Compare a direct-on-line start with the Phase 3 dynamic motor starting engine on the same data; explain every difference. |

### M6.6 | Digital and mixed circuits

| WP | Needs | Deliverable and acceptance |
| --- | --- | --- |
| 6.35 | 02 | Event-driven logic simulator: low, high, unknown and floating, with drive strengths, delays, glitches and bus conflicts. Same input gives the same event order. Endless zero-delay loops are stopped and named. |
| 6.36 | 35 | Logic library: gates, flip-flops, counters, registers, decoders, memories and displays. Setup and hold violations are reported. |
| 6.37 | 24, 35 | Mixed coupling: logic outputs drive the circuit through family voltage, resistance and edge time; circuit voltages become logic through thresholds with hysteresis. The analogue solver steps exactly onto each crossing. |
| 6.54 | 25, 36, 41, 42 | Digital and microcontroller screens: logic analyser, live part panels, serial terminal, debugger. |
| 6.38 | 26, 37, 54 | Pulse counter slice, including a 555 timer and a level shifter between 5 V and 3.3 V logic. |

### M6.7 | Microcontrollers

| WP | Needs | Deliverable and acceptance |
| --- | --- | --- |
| 6.39 | 35 | ATmega328P core (Arduino Uno): full instruction set, memories, interrupts and exact cycle counts, loading HEX and ELF. Run every instruction with random operands against avr8js; any difference is settled with the manufacturer's manual. Record speed. |
| 6.40 | 37, 39 | Peripherals: ports, timers with PWM, ADC, serial, SPI, I2C, external interrupts, EEPROM, watchdog. Pin voltage and ADC input go through the mixed coupling. |
| 6.41 | 36, 40 | Virtual parts as models: LED, button with bounce, keypad, LCD, seven-segment, servo, stepper, H-bridge with DC motor, ultrasonic and temperature sensors, serial terminal. |
| 6.42 | 39 | Debugger engine: run, pause, step, breakpoints, registers, memory, variables and C source lines from ELF. Paused firmware stops circuit time too. |
| 6.43 | 04, 41, 54 | Firmware project: attach a HEX or ELF, or build with a compiler already installed on the user's computer. The compiler is not bundled. Source, build and result hashes are stored together. |
| 6.44 | 33, 43 | Obstacle robot slice: ultrasonic sensor, Uno, H-bridge and two motors. Run the same HEX on a real board and compare pin timing measured with a logic analyser or scope. |

### M6.8 | Exchange and qualification

| WP | Needs | Deliverable and acceptance |
| --- | --- | --- |
| 6.45 | 15, 34, WP-5.19 | Links between suites, done in the application layer: a PLC program controls a drawn plant, and an averaged inverter gives a load or source to the power network. Units, time step and revision are explicit. |
| 6.46 | 25, 27 | Model exchange: netlist for KiCad, scripts, waveforms and project archive. **Optional:** FMI 3 co-simulation import and export. |
| 6.47 | 34, 38, 44 | Speed study on agreed models. Only a measured bottleneck justifies Rust under D14, and the Python version stays as the reference. |
| 6.48 | 45, 46, 47 | Verification matrix, user guide, example gallery, clean installation and combined regression with power, PV and PLC. |
| 6.49 | 48 | Independent audit and release decision: rights, sources, known limits, skipped checks. |

## 5. What can be built independently now

Peter's instruction of 31 December 2026: work as in the first part of Phase 5. One agent builds what stands alone, while the other confirms Phases 3 and 4 and then continues with Phase 5 and Phase 6.

A package is independent when neither it nor anything it needs, at any depth, waits for a package of another phase. A script checked this on the "Needs" column: **33 of the 55 packages are independent, 22 wait.**

### Independent lane, in five batches

| Batch | WPs in order | Needs batch | What Peter can run from the terminal at the end |
| --- | --- | --- | --- |
| 1 Signal engine | 6.00, 6.01, 6.02, 6.03, 6.05, 6.06, 6.10, 6.11, 6.12, 6.13 | none | The servo loop and a sampled loop: data, plot and a page of working |
| 2 Control mathematics | 6.14, 6.16, 6.17, 6.18, 6.19, 6.20 | 1 | A script that linearises a motor loop, reads its margins and tunes it |
| 3 Circuit engine | 6.22, 6.23, 6.24, 6.27, 6.28 | 1 | A transistor amplifier and an input filter from a SPICE netlist, with tolerance spread |
| 4 Converters and machines | 6.29, 6.30, 6.31, 6.32, 6.33 | 1, 2, 3 | A buck converter under closed-loop control, and an induction motor start |
| 5 Digital and microcontroller | 6.35, 6.36, 6.37, 6.39, 6.40, 6.41, 6.42 | 1, 3 | An Arduino HEX file blinking an LED and reading an analogue input |

Each batch ends with a stop: results to Peter, then he opens the next batch. Batches 2 and 3 can be swapped.

### Waiting for another phase

| WPs | Wait for | Reason |
| --- | --- | --- |
| 6.04, 6.08, 6.51 | WP-5.03 | Need the shared job system to accept other suites than power and solar |
| 6.07, 6.09, 6.21, 6.25, 6.26, 6.34, 6.38, 6.43, 6.44, 6.46, 6.47, 6.50, 6.52, 6.53, 6.54 | WP-5.03, WP-5.04 and the canvas of WP-5.39 | Drawing in the workbench, or a slice that uses it |
| 6.15 | WP-5.41 | Compares with the PLC PID |
| 6.45, 6.48, 6.49 | All of these and WP-5.19 | Links between suites and the final audit |

### Paths

| | Paths |
| --- | --- |
| The independent lane works in | `packages/py/qe_circuit/**`, its own specifications, learning notes, benchmarks and examples |
| It touches once, in 6.01 only | `contracts/simulation/**` (new), `packages/py/qe_core/src/qe_core/simulation/**` (new), `packages/ts/contracts/**` (generated), `pyproject.toml`, `uv.lock` |
| It never touches | `apps/web/**`, `qe_api`, `qe_cli`, `qe_report`, `qe_power`, `qe_pv`, `qe_plc`, `qe_core/results`, `qe_core/validation.py`, `packages/ts/canvas/**`, every existing contract folder, `.github/**` |

A trial on 31 December 2026 added an empty `qe_circuit` package to main at `05883bd`: it installed, its test and the boundary check passed, and `pyproject.toml` and `uv.lock` were the only existing files that changed.

**Merge check.** Before each merge, the branch is merged with current main in a scratch worktree and the full test suite runs there, because confirmation of Phases 3 and 4 may change main at the same time.

### Order for the other agent

1. **Confirm Phase 3,** then **Phase 4.** Claude did the last work on both, so another agent confirms them. Corrections go in packages of their own.
2. **Phase 5, integration first:** WP-5.03 and WP-5.04. The Phase 4 merge that they waited for is complete, and this step was opened on main on 31 December 2026 (`1925d93`) with Claude as builder and ChatGPT as reviewer. Whoever holds it finishes it; nobody starts it a second time. It shares no path with the independent lane.
3. **Canvas early:** split WP-5.39. Lifting the general canvas out of the power diagram needs only WP-5.04, and it serves the plant, FBD and HMI editors in Phase 5 and every editor here. Plant symbols and pipes stay in M5.3.
4. **Rest of Phase 5** in its own order, from WP-5.08.
5. **Phase 6 screens** on the finished engines: 6.04, 6.08, 6.07, then the screens and slices of each milestone. It also reviews the engine batches, since it did not build them.

After step 3 nothing blocks 6.04, 6.07, 6.08 and 6.09, so steps 4 and 5 may overlap if Peter wants to see Phase 6 on the screen sooner.

**Shared mathematics, separate code.** The PID in WP-5.41 and the motor start in Phase 3 stay independent of this suite, because each then checks the other.

## 6. Checks at every milestone

| Milestone | Textbook check (private fixture, pass or fail only in public) | Independent engine |
| --- | --- | --- |
| M6.1 | Ogata, 4th edition, Example 5-2, page 236 | Exact second-order solution |
| M6.2 | Astrom and Hagglund, chapter 3; Franklin, Example 4.1, page 77 | SciPy, PLC PID |
| M6.3 | Ogata, Example 12-2, page 840 | python-control |
| M6.4 | Sedra and Smith, 5th edition, Examples 4.3 and 5.4; Najm, section 5.5 | ngspice |
| M6.5 | Mohan, Example 7-1, page 176; Krause, section 3.7 | ngspice, Phase 3 motor start |
| M6.6 | None selected. The library has no digital logic textbook | Truth tables and hand timing |
| M6.7 | None selected. Needs the public ATmega328P manual | avr8js, real board |

Also at every milestone: a recorded browser demonstration, a learning note for Peter, tolerances agreed before the test is run, and no result shown without its model type and solver settings.

## 7. Outside Phase 6

Printed circuit board layout, autorouting, 3D board view, electromagnetic field solution, full MATLAB language compatibility, reading of `.slx` or Proteus project files, code generation for controllers, real-time and hardware-in-the-loop, and certification claims.

## 8. Decisions for Peter

| # | Question | Recommendation |
| --- | --- | --- |
| 1 | Order | Control, analogue, power electronics, digital, microcontrollers |
| 2 | MATLAB-like language | A bounded command window (6.20), not full MATLAB |
| 3 | First microcontroller | ATmega328P. A Cortex-M part later, as its own plan |
| 4 | Board layout (PCB) | Leave to Phase 7 with CAD; export a netlist to KiCad meanwhile |
| 5 | Shared canvas | Split WP-5.39 and bring the general part forward |
| 6 | When to build | Batch 1 of section 5 can start as soon as this plan is approved, beside the confirmation of Phases 3 and 4. Peter opens each batch |

**Adoption path.** As with Phase 5, CI accepts only a branch of a work package already on main. Peter authorises a planning package (proposed WP-6.90) that owns this document, and the document arrives by pull request from its branch. That approves the plan, not the building.
