# Capability and evidence register of the PLC suite

WP-5.00, 30 December 2026. It closes the list of findings (AF) and gaps (AG) of the [product dossier](plc-products.md): each one has a
status, its evidence and the work package that finishes it. The WP that changes a row updates it.

Status: **supported** works and has independent evidence; **limited** works within the stated bounds; **missing** does not exist;
**deferred** waits for a source, a purchase or a later WP. 21 items: 2 supported, 13 limited, 1 missing, 5 deferred.
Last change: WP-5.08, 31 December 2026.

| Item | Subject | Status | Evidence and meaning | Closed by WP |
| --- | --- | --- | --- | --- |
| AF1 | Language subset | limited | `quantic-st-0.1` is frozen by 42 cases. `quantic-st-1.0` (WP-5.05 to 5.07) adds 17 types, arrays, structures, own functions and blocks, loops and a library. Ladder programs are compiled to the same tree (WP-5.16). FBD and SFC do not exist yet. | 5.05, 5.06, 5.16, 5.17, 5.18 |
| AF2 | One ideal cyclic task | limited | Fixed whole-millisecond scans. Several cyclic and event tasks with priorities, interruption and assumed execution times on one CPU: done (WP-5.11), against hand schedules, an independent stepper and the response-time equation. Deadlines, budget, watchdog and a bounded event queue: done, simulated (WP-5.12). No jitter, time slices, several cores or watchdog sensitivity; no time of a real controller. | 5.11, 5.12 |
| AF3 | Order of input and output | limited | Inputs at the scan start, outputs at the next boundary. Several programs of one task run in list order and see shared tags in the same scan; worked by hand, and stopped and resumed at every cycle. With several tasks inputs are copied at the start of a task and outputs given at its end (WP-5.11). Products differ (dossier A5, A6, A10), so a trace comparison needs a declared mapping. | 5.08, 5.35 |
| AF4 | Study against engine interface | limited | Events carry every elementary type. Analog channels with scaling, limits, filter, deadband, stale values and quality work in studies of a task and of a CPU (WP-5.14), against hand cases and the closed formula of the filter. Raw values are exact: no resolution, noise, conversion time or status word of a product, and no field signal through an electrical model. | 5.14 |
| AF5 | TON | supported | Handwritten traces in both languages: preset 0, never given, longer and shorter while it runs. Agrees in shape with source A19. No parity claim. | 5.07 |
| AF6 | Skipped and repeated calls | limited | Worked by hand for all blocks. The policy is a named property of the profile (`timer_clock`): ET is measured from a start time, so time between calls counts and a second call in a scan adds none. Private study notes of a training simulator record another policy, in which each call adds the scan time. Which one a given product uses is not known. | 5.07 |
| AF7 | Omitted inputs | supported | Both rules exist, each tied to its language. `quantic-st-1.0` keeps the value of the previous call (S1) and warns when no call ever gives an input; `quantic-st-0.1` resets it, as before. S2 refuses such a call, so a program for that product needs all inputs. | 5.02, 5.07 |
| AF8 | Counter policy | limited | CTU stops at PV as Bolton p. 246 and S8 state. S9 says that counting goes on to 32767, so the count value beyond PV differs between products; Q does not. CTD stops at 0. Nothing wraps. Private study notes describe a family that wraps with overflow flags. | 5.07 |
| AF9 | Restart and retained values | missing | RETAIN is refused; no warm or cold restart. | 5.13 |
| AF10 | Numbers | limited | Binary32 on assignment, INT and TIME with faults. Since WP-2.6 an overflow in the middle of an expression also stops the run. | 5.05 |
| AF11 | Plant coupling | limited | One authored motor-starter table with one scan of feedback delay. | 5.19, 5.20 |
| AF12 | Evidence | limited | Handwritten tables, 13 new corner cases and the freeze. No run of another product. | 5.35 |
| AF13 | Closed loops | limited | A control library in Structured Text (WP-5.41): PID in three discrete forms with limits, anti-windup, manual and automatic, tracking for a cascade, and a ratio station. Agrees with the polynomial difference equation of Astrom and Hagglund and with hand steps. No automatic tuning, no gain scheduling, no output for motor-driven valves, no comparison with a product. | 5.41 |
| AG1 | Siemens simulator documents | limited | The two manuals of the dossier were refused. A public read-me of S7-PLCSIM V21 now exists (S3); it is found, not yet studied. TIA Portal V21.1 was announced on 19 November 2026 (S4), after the dossier. | 5.07, 5.35 |
| AG2 | Rockwell edition and activation | deferred | Logix Designer 38.02 is current (S5). The edition matters only when a licensed copy is used for a comparison. | 5.35 |
| AG3 | Text of IEC 61131-3 | deferred | Edition 4 (2025) is bought at release (D18). Until then rules come from product documents and owned books, and no conformance is claimed. | 5.07, 5.35 |
| AG4 | OpenPLC licences | deferred | Editor 4.2.11 is current and GPL-3.0 (S6): a separate process at most, never an import. | 5.32, 5.35 |
| AG5 | Beremiz licences | deferred | Not refreshed. GPL and LGPL parts: a separate process at most. | 5.32, 5.35 |
| AG6 | PLC inventory of the Copperbelt | deferred | Needs a dated list from a plant that permits its use. No installed base is claimed. Synthetic plants are used. | 5.46 |
| AG7 | Fixtures for scan, tasks and restart | limited | Input change between scans and dependent assignments: done, by hand. Dependent assignments across programs and two writers of one tag: done, by hand (WP-5.08). Two and three tasks with a skipped release: done, by hand (WP-5.11). Watchdog, missed deadline and full queue: done, by hand (WP-5.12). Warm and cold restart with retained variables, blocks and tags: done, by hand and against a simulation in steps of time (WP-5.13). | 5.11, 5.12, 5.13 |
| AG8 | Fixtures for timers and counters | limited | Hand cases for every block of `quantic-iec-1.0`: zero and changed preset, omitted and never given input, skipped and repeated call, reset and load with an edge, count at the limits. The results of real products remain unknown. | 5.07, 5.35 |
| AG9 | Fixtures for plant and operator screen | limited | Feedback delay is in the handwritten table. Overload together with reset has a rule but no hand case. Stale signals and alarm acknowledgement do not exist yet. | 5.14, 5.19, 5.29 |

## Requirements that follow for the new language profile

All four are met by WP-5.01, WP-5.02 and WP-5.07.

1. The program representation records whether an input was given (WP-5.02).
2. An omitted input keeps its previous value and starts with its initial value; a block input that was never given is reported as a
   warning (WP-5.07).
3. The timer policy for skipped and repeated calls is a named property of the instruction library, not hidden in the engine (WP-5.07).
4. `quantic-st-0.1` keeps its behaviour. A program changes profile only by an explicit migration that lists what will differ (WP-5.01).

## Sources of this refresh

All read on 30 December 2026. The dossier keeps sources A1 to A29. Facts are cited; no text, screen or program is copied.

| ID | Source | Read | Rights |
| --- | --- | --- | --- |
| S1 | [Schneider Electric, Machine Expert, management of function block inputs](https://product-help.schneider-electric.com/Machine%20Expert/V1.1/en/m241pto/m241pto/PWM_FG_Generalities/PWM_FG_Generalities-3.htm) | Search extract of the section on input variables | Public product help, all rights reserved |
| S2 | [Kollmorgen KAS, missing input parameters](https://webhelp.kollmorgen.com/kas4.03/Content/3.UnderstandKAS/PLCopen-General-Rules/Missing-Input-Parameters.htm) | Search extract | Public product help, all rights reserved |
| S3 | [Siemens, S7-PLCSIM V21 read-me](https://cache.industry.siemens.com/dl/files/163/109997163/att_1348297/v1/Readme_enUS_en-US.pdf) | Search extract only | Public download, all rights reserved |
| S4 | [Siemens press release on TIA Portal V21.1](https://press.siemens.com/global/en/node/7501) | Search extract | Public press text |
| S5 | [Rockwell, Logix Designer 38.02 release notes](https://www.rockwellautomation.com/en-ca/docs/studio-5000-logix-designer/38-02/releasenotesmainenu-ditamap/studio-5000-logix-designer-application-release-not.html) | Search extract, July 2026 | Public product help, all rights reserved |
| S6 | [OpenPLC Editor releases](https://github.com/Autonomy-Logic/openplc-editor/releases) | Search extract | Program GPL-3.0; the runtime has its own licence (dossier A21) |
| S7 | [CODESYS releases](https://www.codesys.com/ecosystem/release-lifecycle/releases-updates/filter_communication/) | Search extract. 3.5.22.30, the version of the dossier, is still the newest one seen | Public product page |
| S8 | [Beckhoff, TwinCAT 2 CTU](https://infosys.beckhoff.com/content/1033/tcplclibstandard/11931079179.html) | Search extract: CV rises only while it is smaller than PV | Public product help, all rights reserved |
| S9 | [Panasonic, CTU](https://infohub.industry.panasonic.eu/data/fpwin/en/topics/t-0000018477.html) | Search extract: counting continues beyond PV to 32767 | Public product help, all rights reserved |
| P1 | Private study notes, PLC training simulator family | Timer policy and instruction state notes. They describe their own model, not runs of the product | Private library, never copied |

WP-5.07 went back to S1 and S2 before it used the rule. S1 was read as a summary of the whole page: it gives the rule for missing
inputs and for the first call, and says nothing about blocks that are not called. S2 is one sentence and was read in full.
