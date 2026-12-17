# Native Newton-Raphson candidate
S(V) = V conjugate(Y V). The active mismatch is Pspecified - Pcalculated
at PV and PQ nodes; the reactive mismatch is Qspecified - Qcalculated at PQ
nodes. In polar coordinates the four Jacobian blocks are derivatives of
active and reactive powers with respect to voltage angle and magnitude.
The sparse factorization is recomputed each iteration because values change.
A converged iterate meets the declared mismatch threshold; exhausting the
iteration limit is not evidence of physical infeasibility. Branch powers are
computed from the individual branch stamp, not an aggregate Ybus entry.
The current implementation supports the constant-power compiled subset.
Q-limit switching, voltage-dependent loads, complete calculation traces,
independent reference cases and complete power balance remain acceptance work.
