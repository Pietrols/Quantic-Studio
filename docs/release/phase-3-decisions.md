# Decisions to review with Peter

Peter asked on 30 December 2026 to finish Phase 3 while he was away and to review the decisions afterwards. Each line can still be
changed. "Cost to change" is how much work it is to go the other way.

| # | Decision | Why | Cost to change |
| --- | --- | --- | --- |
| 1 | New low-voltage fault studies start with the voltage factor 1.05 in the transformer and generator corrections (CC-17) | gives the higher current, the safe side for equipment; the standard edition behind it is not owned | one default |
| 2 | Transformer tolerance and cable temperature count only when you fill them in (CC-17) | old studies keep their numbers | small |
| 3 | Machine, relay and cost data live in the study command, not in the network (CC-16, CC-19) | the network contract stays small; the price is that two studies can repeat data | large later, so decide before many projects exist |
| 4 | Untransposed lines are given to the unbalanced study only (CC-20) | no other study uses them yet | medium |
| 5 | A project gets a copy of a library type, never a link (CC-18) | a new library cannot change an old study | medium |
| 6 | No prices, cost curves or converter factors are shipped (CC-18) | no source for them | none, add with a source |
| 7 | One general regulator, one steam and one hydro turbine (CC-19) | covers the textbook cases; named IEEE models each need their own fields | medium for each model |
| 8 | PowerFactory DGS is read; an ETAP import is not built | no published text format was found for ETAP | large, needs a format |
| 9 | Public benchmark networks are not stored here (WP-3.2) | the licence of the case files does not cover it | small |
| 10 | Old example files stay where they are (WP-3.6) | the old workbench and command line read them until WP-3.59 | small |
| 11 | Every push to the web workflow records the case9 demo and keeps it with the run | Phase 3 asks for a recorded demo; it runs on push only | one line |
| 12 | Packages with evidence are marked Done on the integration branch (WP-3.60) | the working rules ask for it; it counts only when the manager merges | none |
| 13 | The new workbench is the start page now; the first workspace moved to `classic.html` (WP-3.59) | Peter approved the switch on 30 December; the old power files go after the audit | three lines |

## Decided by Peter on 31 December 2026

- No standard is bought before the product is built, tested and ready to release. IEC 60909-0 and IEEE 1584-2018 stay on the list for that
  moment. Until then the engines rest on the books and studies we have, and every report names the source it used.
- The licence of Quantic Studio waits as well.

## Measured: where Python is too slow

Transient stability with rotor circuits and the search for the critical time. The slowest case found has two machines and needs
127,000 slopes, which took 65 s and takes 51 s after cutting repeated work. About half of a slope is one routine, `Rotors.currents`:
a 4 by 4 system solved four to five times. The same equations in compiled code (gcc -O2, a throwaway test) gave the same currents to
1e-15:

| | Python with NumPy | compiled |
| --- | --- | --- |
| one call, two machines | 135 microseconds | 0.86 microseconds |

NumPy is fast on large arrays; here the arrays have two to four numbers, so nearly all the time is overhead. With many machines the gap is
smaller. This is the kind of measured bottleneck that D14 keeps for Rust. Not started: it needs its own package.

## Not decided, because they are yours

- Whether the dry run of WP-3.0 is still wanted.
- Whether a Rust kernel for the stability study is built now or later.
