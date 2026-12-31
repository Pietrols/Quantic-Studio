# Proposal CC-24: simulation model v1

Status: **built with WP-6.01 on 2026-12-31. Peter approved the build that day ("get started, keep going until you're done with your 33
packages"). The choices below are Claude's and are listed for his review.**

Four new schemas in `contracts/simulation/`. No existing contract changes.

## Choices worth knowing

1. **Lines and nodes are separate lists.** A line has a direction, a node has none. One list for both would hide a real difference.
2. **The element type is a name, not a list in the schema.** Otherwise each new part would be a contract change.
3. **Values may be text expressions.** The model keeps `K/J`, not the number it gives, so that changing `K` changes everything.
4. **Units are written where a value is given.** Inside, everything is SI.
5. **A drawing is a separate document.** Moving a symbol cannot change a result or its fingerprint.
6. **Waveforms are binary with a JSON header.** Two million rows as JSON would take about ten times the space and time.
7. **Two rows with one time mark a jump.** This is how a step in a plot stays vertical.
8. **Sample times may be fractions** such as `1/3`, kept exact.
