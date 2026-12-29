# Island discovery

Closed ideal switches have already merged terminal nodes during native network
preparation. The remaining active equipment forms edges. Connected components
identify electrically distinct islands. A component with no slack is reported
unsupplied; a component with several declared slacks has an ambiguous reference.

The AC solvers (Newton-Raphson, fast-decoupled and Gauss-Seidel) solve each
supplied island on its own and merge the results. A dead feeder no longer stops
the live network. The merged status is:

- converged: every island is supplied and converged.
- partial: every supplied island converged, and some nodes have no source. Those
  nodes have no voltage (NaN) and are named in the diagnostics.
- a failure status: at least one island with a source did not converge or has
  several references. The whole result is then invalid.

Every trace entry names the reference node of its island.

The current candidate does not automatically promote a voltage-regulating
machine or choose between several external grids at different nodes. That
priority selection is still required before WP-3.13 acceptance.
