# Legacy conversion candidate
Migration requires an explicitly known grid frequency; v0.2 does not store it.
Equipment IDs and direct rated data are retained. Source control derives from
legacy bus roles. Unknown top-level fields and unresolved PQ source dispatch
are named warnings. The reverse projection supports active, direct equipment
only and rejects new equipment it cannot represent. Existing examples remain
at their original paths and versions until migration and regression acceptance.
The existing engines retain their old interfaces; explicit solve_v1 wrappers
project at their boundary. This is not a claim of equivalence for arbitrary v1
models or for solver results that have not been independently compared.
