# Proposal CC-20: lines with a phase impedance matrix

Status: **built on the integration branch on 2026-12-30 with WP-3.30. Decided by Claude under Peter's instruction of 30 December
to take decisions while he is away; for his review.**

The unbalanced load flow command gets one optional list, `untransposed_lines`: the line, and six complex values per km (three phases and
three pairs). They replace the series data of that line in this study only. Without the list a command means what it meant.

The matrix is in the command and not in the network, because only this study uses it. When fault studies need it too, it should move
into the line type.

A matrix that no line can have is refused with the code `LINE_MATRIX` and the name of the line: R may not have a negative eigenvalue, and
every eigenvalue of X must be above zero.

The result has one more table: phase voltages with their angles.
