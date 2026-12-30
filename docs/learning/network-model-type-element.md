# Network types, elements and terminals

The data model separates equipment identity, its connected terminals and the
manufacturer or user-specified rating. A line type can be reused on many line
elements; each element records its own length and connections. An instance
override is explicit rather than a silent mutation of a shared type.

A terminal is a physical connection point, not necessarily a numerical bus.
Closed ideal switches can join terminals into one electrical node. The circuit
topology and controls then determine the role of each node: a voltage and angle
reference, voltage-controlled generation, or power-specified injection.

A scenario changes operating data without changing base equipment. For example,
a switch position or a power dispatch can change between cases while its rated
current and the line impedance remain fixed.

The subsequent solver converts line impedance into per-unit values on the
selected base: Z_base = V_base^2 / S_base, Z_pu = Z_ohm / Z_base.
The units are consistent for line-to-line kV and three-phase MVA. A type stores
physical rated values, not a result from a specific study. See PLAN.md WP-3.1
for the solver preparation and independent verification requirements.
