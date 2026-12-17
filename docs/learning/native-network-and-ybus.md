# Native network compilation candidate
For a balanced three-phase model, Zbase = Vbase^2 / Sbase and zpu = Z/Zbase.
A pi branch has y = 1/z, diagonal y + jb/2 and mutual entry -y.
A tapped transformer with complex ratio a has entries y/|a|^2, -y/conj(a),
-y/a, and y. The stored rated voltage ratio is normalized to the two node
bases, and impedance is referred from the rated secondary to the system base.
These equations are the original PLAN.md WP-3.1 formulations; no licensed
reference data is included. COO triplets are converted into sparse CSR. Closed
ideal switches collapse equal-base terminal IDs. This candidate supports direct
two-terminal lines and transformers, shunts and constant-power loading.
Type resolution, three-winding stamps, control validation, topology checks,
factorization provenance and benchmark equivalence remain acceptance work.
