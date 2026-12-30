# Automation contracts v1 (CC-22)

Schemas: `contracts/automation/project.schema.json`, `diagram.schema.json`, `capability-profile.schema.json`. Python rules:
`packages/py/qe_core/src/qe_core/automation/`. TypeScript: `@quantic/contracts`. Reasons: `proposals/cc-22-automation-v1.md`.
We do not own IEC 61131-3 and claim no conformance with it.

## Project

| Part | Holds |
| --- | --- |
| `data_types` | enumerations, structures and aliases |
| `program_units` | programs, functions and function blocks: variables as data, statements as text |
| `controllers` | the profile, `resources` and `io_modules` |
| `resources` | `tags`, `tasks` (cyclic or event) and `program_instances` |
| `program_instances` | one program, its task, and `connections` from its variables to tags |
| `io_modules` | `channels`, digital or analog, each with a tag or `null` |
| `devices`, `processes` | field devices that own tags; the motor starter of CC-6 |

A type is a name (`"INT"`, `"Mode"`, `"TON"`), a text length (`{"string_length": 20}`) or an array
(`{"array": [{"low": 1, "high": 10}], "of": "REAL"}`).

Stored values: TIME is whole milliseconds; an enumeration value is its name; an array is a flat list with the last index
fastest; a structure is an object, and a missing field starts at its own initial value. LINT, ULINT and LWORD beyond
9007199254740991 are decimal strings.

## Diagnostics

Each names the element type, the element ID and the field. The document is never changed.

| Code | Meaning |
| --- | --- |
| `SCHEMA_VERSION`, `SCHEMA_INVALID`, `NONFINITE`, `NESTING` | the document has the wrong version or shape |
| `DUPLICATE_ID`, `DUPLICATE_NAME`, `RESERVED_NAME` | identity; names ignore case |
| `MISSING_LINK`, `DUPLICATE_LINK`, `CONNECTION_TYPE`, `CHANNEL_TYPE`, `WIRING_TYPE` | a link points nowhere, twice, or to the wrong type |
| `UNKNOWN_TYPE`, `TYPE_STRUCTURE`, `ARRAY_BOUNDS`, `BLOCK_IN_TYPE`, `BLOCK_SECTION` | the type does not exist, contains itself or is too large |
| `INITIAL_VALUE`, `CONSTANT`, `RETAIN`, `RETURN_TYPE`, `VARIABLE_SECTION` | the declaration is not allowed |
| `UNKNOWN_UNIT`, `UNIT_ON_TYPE` | the unit is not known, or the type carries none |
| `UNKNOWN_PROFILE`, `PROFILE_TYPE`, `PROFILE_UNIT`, `PROFILE_LANGUAGE` | the controller profile lacks what the program needs |
| `SEVERAL_WRITERS` (warning) | two programs write one tag |
| `NOT_REPRESENTABLE` | the project uses more than CC-6 can hold |

Limits (our choice): 65536 elements in one type, types nested 32 deep, bodies of 65536 characters.
