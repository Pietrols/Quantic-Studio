# Native Newton-Raphson candidate
S(V) = V conjugate(Y V). The active mismatch is Pspecified - Pcalculated
at PV and PQ nodes; the reactive mismatch is Qspecified - Qcalculated at PQ
nodes. In polar coordinates the four Jacobian blocks are derivatives of
active and reactive powers with respect to voltage angle and magnitude.

## Where the iteration starts

Newton-Raphson only converges from a point near the solution. A flat start puts
every angle at zero, but a star-delta transformer turns the whole network behind
it: 150 degrees for clock number 5. From zero the first step is then so wrong
that voltage magnitudes go negative. The start therefore follows the phase
shifts outward from the reference node:

    theta_j = theta_i - shift_ij      (the angle at which no power flows)

Without phase shifts this is the ordinary flat start at the reference angle.
Only the start changes; the equations and the converged answer do not.

## Each iteration

The sparse factorization is recomputed each iteration because values change.
A converged iterate meets the declared mismatch threshold; exhausting the
iteration limit is not evidence of physical infeasibility. Branch powers are
computed from the individual branch stamp, not an aggregate Ybus entry.
Near the solution the error roughly squares at each step, for example 1e-3, 1e-6,
1e-12. That is why four or five iterations are enough on any network size.
Q-limits, taps, remote voltage control, load models and shared slack are explained
in load-flow-controls.md.
