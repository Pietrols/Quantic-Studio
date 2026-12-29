# Gauss-Seidel load flow candidate

The nodal relation S_i = V_i conjugate(sum_j Y_ij V_j) rearranges to the
sequential complex-voltage update. At each non-reference node use the latest
neighbour voltages, and relax the result by the explicitly selected factor.
A PV node calculates reactive power from the current iteration and restores
its voltage magnitude. Check the actual active/reactive power mismatch against
the requested MVA tolerance; iteration exhaustion is not a solved result.

This is an initial GS implementation for the direct constant-power subset.
The XB/BX candidate assembles B-prime and B-double-prime separately and
factors each once per study. Private benchmark coverage, Q-limit
controls and the series capacitor failure case remain acceptance work.
