# Simulation contracts, version 1 (CC-24)

Schemas in `contracts/simulation/`. Checks that a schema cannot make are in `qe_core.simulation`.

| Contract | Holds |
| --- | --- |
| `model` | parameters, systems with elements, lines and nodes, solver settings, signals to record |
| `diagram` | positions, rotation, routes and notes; refers to the model by ID |
| `result` | status, solver counts, messages, working, provenance, name of the waveform file |
| `waveform-header` | signals with units, chunks with row counts, times and checksums |

**Values.** A field is a number, true or false, a text expression such as `K/J`, a list, a matrix, or `{"value": 5, "unit": "mH"}`.

**Element types** are names, and the engine owns the catalogue. A new element needs no contract change. `validate_model(model, describe)`
takes the catalogue as a function, so `qe_core` knows no engine.

**Identity.** `fingerprint(model)` is the SHA-256 of the engineering content. Display names, descriptions and the order of lists do not
count; parameter names do, because expressions use them.

**Checks:** duplicate IDs, missing links and ports, ports of the wrong kind, an input with two lines, a terminal in two nodes, a system
that contains itself, unknown units, numbers that are not finite, unsupported versions. Each names the element and the field.

**Waveform file.** `<name>.bin` holds little-endian binary64 rows: time in seconds, then one column per signal. The header is replaced
as a whole after every chunk, so a running or broken run stays readable up to its last chunk.
