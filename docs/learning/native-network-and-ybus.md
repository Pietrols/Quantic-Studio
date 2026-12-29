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
ideal switches collapse equal-base terminal IDs. Almost every entry of Ybus is zero
(a node connects to two or three others), so only the nonzero entries are stored.

## Transformers from the rating plate

The short-circuit test gives uk (percent) and the copper loss Pcu:

    |z| = uk / 100      r = Pcu / Sn      x = sqrt(z^2 - r^2)

on the transformer rating. Example: 1 MVA, uk 5 %, Pcu 30 kW gives r = 0.03,
x = 0.04. Data comes from the type, then the overrides of the instance; a null
override means the type value applies.

The clock number of the vector group gives the phase shift, 30 degrees per hour,
with the LV side lagging. Dyn5 lags by 150 degrees.

A tap changer moves the rated voltage of its own winding by
f = 1 + (position - neutral) step. The impedance is taken as constant on the other
winding. With taps on the HV side only the ratio changes. With taps on the LV side
the ratio is divided by f, and the impedance, which is referred to that winding,
follows f squared. This is one physical effect seen from the moving winding, not
the tap applied twice.

## Three windings

Tests are made on winding pairs. The star equivalent has one leg per winding:

    Zh = (Zhl + Zht - Zlt) / 2      and the same for the other two

One leg is often slightly negative. That is correct: only the pair values are
physical. The pair impedances are per unit on the smaller rating of the two windings.
