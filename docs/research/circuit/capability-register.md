# Capability register for circuits and control

Opened by WP-6.00 on 31 December 2026. Every gap of the WP-2.27 dossiers and every requirement that the private studies of a block
simulator and of a circuit and microcontroller simulator gave has a status and an owner. `supported` means built and tested here; it
never means the same as another product. No commercial program was run.

## Gaps of the block simulator dossier

| Gap | Status | Where it is handled |
| --- | --- | --- |
| SG1 lawful copy with exact release | missing | Peter: comparison runs on licensed copies of the sister companies |
| SG2 complete block and default coverage | limited | the catalogue of 6.05, 6.11, 6.13, 6.14; `python -m qe_circuit blocks` lists it |
| SG3 parameters of devices, machines, heat | limited | 6.24, 6.32, 6.33: the user gives values with their source; nothing is invented |
| SG4 independent references for equations, events, start values | supported | 6.10 to 6.13: exact solutions, SciPy, matrix exponential |
| SG5 conversion of old projects | deferred | outside Phase 6 (plan, section 7) |
| SG6 model exchange (FMI) | deferred | 6.46, optional |
| SG7 user evidence, hardware in the loop | deferred | outside Phase 6 |
| SG8 page checks of owned books | supported | section 6 of the plan; private fixtures |

## Gaps of the circuit and converter dossier

| Gap | Status | Where it is handled |
| --- | --- | --- |
| CG1 exact installed copies | missing | as SG1 |
| CG2 licence of a free circuit simulator and its models | deferred | not used; users load their own models (6.27) |
| CG3 audit of ngspice components | limited | separate process, only to make reference files (6.24) |
| CG4 terms of a compiler for physical models | deferred | not used |
| CG5 versions of an open block simulator | deferred | not used |
| CG6 modes of model exchange | deferred | 6.46 |
| CG7 microcontroller timing, firmware formats | limited | 6.39 to 6.42, from the public manual; one device |
| CG8 independent benchmarks | limited | per package; no ranking of products |
| CG9 page checks | supported | as SG8 |

## Requirements from the private studies

| Requirement | Status | WP |
| --- | --- | --- |
| Compile in phases, each with a stable input | supported | 6.02 |
| Separate graphs for direct dependence and for wires | supported | 6.01, 6.02 |
| Loops found as strongly connected groups and lowered to a residual | supported | 6.02, 6.12 |
| Unique, contradictory and undetermined loops told apart | supported | 6.12 |
| Exact fractions for sample times | supported | 6.11 |
| Declared snapshot rule for samples that coincide | supported | 6.11 |
| Trial steps store nothing and write nothing | supported | 6.10 |
| Events located, with the limit of the method stated | supported | 6.13 |
| Rest and motion as different modes for friction | supported | 6.13 |
| Both values at a jump kept in the record | supported | 6.03 |
| Node equations keep the name of their parts | supported | 6.22 |
| Floating circuit and contradictory sources told apart | supported | 6.22 |
| Rows scaled before rank is judged | supported | 6.12, 6.22 |
| Start targets kept apart from equations | supported | 6.23 |
| Exchange of signals and circuit inside one trial step | supported | 6.29 |
| Ideal switches with located instants and named impossible states | supported | 6.30 |
| Every converter switched and averaged, with the limit of the average told | supported | 6.31 |
| Losses only from tables of the user, missing tables named | supported | 6.32 |
| Recovery time of thyristors, dead time of a leg | missing | specification of batch 4, section 2 |
| Machines with linear magnetic circuits | supported | 6.33 |
| Saturation and iron losses of machines | missing | specification of batch 4, section 5 |
| Category of a part is a label, the model decides the engine | supported | 6.27 |
| Comparison with ngspice on the same netlist | supported | 6.24: 20 netlists, answers of ngspice-42 stored |
| Nine drive levels of a logic pin | supported | 6.35: eight; the ninth, "does not matter", is never a level of a node |
| Conflicts, swallowed pulses, setup and hold violations and endless loops named | supported | 6.35, 6.36 |
| Logic families as thresholds, resistances and edge times | limited | 6.37: one family built in, others from the user's data sheet |
| Firmware loaded before reset, clock and pins as run inputs | supported | 6.39: the program is a field of the model and part of its hash |
| Every instruction compared with an independent simulator | supported | 6.39 |
| Unmodelled peripherals reported when a program uses them | supported | 6.40 |
| Source level debugger that stops the circuit too | supported | 6.42: DWARF 4 of avr-gcc tested |
| Other processors, code in assembler or C compiled here | missing | one device; compile outside and load HEX or ELF |
| Subsystems that run on a condition, with a declared rule for their states | supported | 6.14 |
| Dead time that keeps jumps | supported | 6.14 |
| Linear model between two lines of a drawing, with the blocks that have none named | supported | 6.18 |
| Script language without access to the computer | supported | 6.20 |
| Import of scripts of another product | missing | the language is familiar, not compatible; unknown commands are named |
| Units through long expressions | missing | recorded in the specification, section 8 |
| Code generation, real-time run | deferred | outside Phase 6 |
