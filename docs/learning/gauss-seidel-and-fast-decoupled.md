# Gauss-Seidel load flow candidate

The nodal relation S_i = V_i conjugate(sum_j Y_ij V_j) rearranges to the
sequential complex-voltage update. At each non-reference node use the latest
neighbour voltages, and relax the result by the explicitly selected factor.
A PV node calculates reactive power from the current iteration and restores
its voltage magnitude. Check the actual active/reactive power mismatch against
the requested MVA tolerance; iteration exhaustion is not a solved result.

This is an initial GS implementation for the direct constant-power subset.
The XB/BX candidate assembles B-prime and B-double-prime separately and
factors each once per study. Both use the shared outer loop for Q limits and taps
(load-flow-controls.md).

A series capacitor has negative reactance. It weakens the diagonal of Y against the
neighbouring entries, and Gauss-Seidel needs a dominant diagonal to converge. The
tests hold a small network where Newton-Raphson solves and Gauss-Seidel does not.
It reports that it did not converge and gives no voltages.
