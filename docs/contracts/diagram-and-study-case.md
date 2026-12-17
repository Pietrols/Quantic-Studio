# Diagram and study case v1 candidate
Diagram records store symbols by ID independently of equipment identity. Multiple
symbols may refer to one element. Connections refer to symbol IDs.
Study cases select grids, a scenario and a set of commands; the case validator
checks scenario and grid references against the network. Load-flow commands name
an explicit method; defaults are declared in the contract from WP-3.5.
A run uses a SHA-256 hash of immutable canonical JSON inputs and separate engine
identity, lifecycle, convergence and limit assessment. Only completed converged
runs with a trace may expose a valid result. Queued or running runs can fail or
cancel; terminal states cannot transition again. A cancellation acknowledgement
is not confirmation of process termination. The later API must stop the worker,
reject late results by run ID and input hash, and persist terminal state before
releasing the slot. No API or storage implementation is claimed here.
