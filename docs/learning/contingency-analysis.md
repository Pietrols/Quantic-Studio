# DC load flow and contingency analysis

## DC load flow

For small angles, voltages near 1 pu and negligible resistance, the active power
in a branch is

    P_ij = b_ij (theta_i - theta_j - shift_ij),     b_ij = 1 / (a x_ij)

Summing at every node gives one linear system, B theta = P + A^T b shift. It needs
no iteration and always solves on a connected network, but says nothing about
voltage, reactive power or losses.

## N-1

A network is N-1 secure when any single element can fail without exceeding a limit.
The study takes each element out, solves again with full AC and lists overloads,
voltages outside limits and load that lost its supply. The start point is the
intact solution, which is close; if that fails the case is retried from flat.
Losing supply is not a failed calculation: the remaining network is solved and the
dead terminals and their demand are named.

## Screening with distribution factors

Solving thousands of outages takes time, so the DC model can rank them first.
Opening branch k has the same effect as injecting a pair of powers at its ends that
cancels its flow. For a unit pair at the ends of k let phi = B^-1 a_k and

    h_lk = b_l (phi_i(l) - phi_j(l))        share of the pair flowing in l
    f_l after = f_l + f_k h_lk / (1 - h_kk)

B is factored once for all outages. h_kk = 1 means k is the only path between its
ends, so its loss splits the network. DC cannot judge that, so such outages always
rank first.

DC ignores voltage and reactive power, so its ranking differs from AC. An outage
that was not solved with AC is reported as not evaluated. It is not reported as safe.
