# Native network compilation candidate
For a balanced three-phase model, Zbase = Vbase^2 / Sbase and zpu = Z/Zbase.
A pi branch has y = 1/z, diagonal y + jb/2 and mutual entry -y.
A tapped transformer with complex ratio a has entries y/|a|^2, -y/conj(a),
-y/a, and y. The stored rated voltage ratio is normalized to the two node
bases, and impedance is referred from the rated secondary to the system base.
These equations are the original PLAN.md WP-3.1 formulations; no licensed
reference data is included.

## What goes into a study

Preparation decides which equipment is in the study before any mathematics.
Equipment wholly inside an unselected grid is skipped. Equipment that is in
service but connects to an out-of-service terminal, or ties to an unselected
grid, is disconnected at every side and named in a warning, because removing it
can change the answer. This means the charging current of a line left energised
from one end only is not modelled; the warning tells the user which line.

Several sources may control the voltage of one busbar, as generators in parallel
do in a real station. Their setpoints must agree, otherwise the study stops and
names the machine. Their active powers add. A slack source on the busbar takes
priority and fixes the angle. Only the total reactive power of the busbar is
determined by load flow; sharing it between the machines needs a further rule
(for example in proportion to rating) and is not calculated yet.

## Assembly
 COO triplets are converted into sparse CSR. Closed
ideal switches collapse equal-base terminal IDs. This candidate supports direct
two-terminal lines and transformers, shunts and constant-power loading.
Type resolution, three-winding stamps, control validation, topology checks,
factorization provenance and benchmark equivalence remain acceptance work.
