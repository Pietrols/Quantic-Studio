# Automation contracts v1 (CC-22, CC-25)

Schemas: `contracts/automation/project.schema.json`, `diagram.schema.json`, `capability-profile.schema.json`. Python rules:
`packages/py/qe_core/src/qe_core/automation/`. TypeScript: `@quantic/contracts`. Reasons: `proposals/cc-22-automation-v1.md`, `proposals/cc-25-ladder-and-analog-channels.md`.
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

A project has `schema_version` 1.0.0. It needs 1.1.0 when it uses one of the two parts below. Nothing else differs.

## Ladder programs (1.1.0)

`"body": {"language": "ld", "rungs": [...]}` stands where Structured Text has `{"language": "st", "text": "..."}`. Declarations
stay the same.

| Part | Fields | Meaning |
| --- | --- | --- |
| rung | `id`, `condition`, `outputs`, optional `comment` | rungs run from top to bottom |
| series | `series` | all of them, from left to right. Empty: power always passes |
| parallel | `parallel`, two or more | one is enough; all of them are looked at, from top to bottom |
| contact | `id`, `contact` (`open`, `closed`), `operand` | passes power when TRUE, or when FALSE |
| comparison | `id`, `compare` (`=`, `<>`, `<`, `<=`, `>`, `>=`), `left`, `right` | a comparison as a contact |
| block | `id`, `block`, `power_in`, `power_out`, `arguments` | a function block instance, called in every run |
| coil | `id`, `coil` (`normal`, `negated`, `set`, `reset`), `operand` | writes the power; set and reset write only with power |
| calculation | `id`, `calculate`, `value` | `calculate := value` while the rung has power |

Operands, targets and values are short Structured Text expressions. The order of the lists is the order of execution, and no
position is stored. An edge is a block (`R_TRIG`, `F_TRIG`), so no contact has a hidden memory. There are no jumps, no labels and no
master control. A `?` stands for a place that is not
filled in yet. How rungs run, and in which profiles: `docs/specs/plc-ladder.md`.

## Analog channels (1.1.0)

Optional parts of a channel whose `signal` is `analog`. An output may have `scaling` only. There is no default threshold: what is
not given is not checked.

| Part | Fields | Meaning |
| --- | --- | --- |
| `scaling` | `raw_low`, `raw_high`, `low`, `high`, optional `unit` | the line through two points that the user enters; it may fall. The tag is REAL or LREAL and has the same unit |
| `limits` | `under`, `over`, `answer`, `value` | a raw value below `under` or above `over` is bad. The tag then gets the `last` good value, the `low` or `high` end of the scaling, or `value` |
| `filter_ms` | | time constant of a first order filter. The tag is REAL or LREAL |
| `deadband` | | a smaller change, in engineering units, is not passed on |
| `stale_after_ms` | | without a new raw value for this long the value is bad |
| `quality_tag_id` | | a BOOL tag of its own that is TRUE while the value is good |

Until WP-5.14 calculates them, a program whose project has one of these parts is not run (`CHANNEL_PART`). It is never run as if the
part were not there.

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
| `INCOMPLETE`, `DUPLICATE_OUTPUT` (warning) | a place of a rung is not filled in yet; an output is written twice |
| `RUNG_LIMIT` | a rung has too many elements or too many groups inside each other |
| `CHANNEL_PART`, `CHANNEL_RANGE`, `CHANNEL_UNIT` | a part does not belong to this channel, its numbers contradict each other, or its unit is not that of the tag |
| `UNKNOWN_PROFILE`, `PROFILE_TYPE`, `PROFILE_UNIT`, `PROFILE_LANGUAGE` | the controller profile lacks what the program needs |
| `SEVERAL_WRITERS` (warning) | two programs write one tag |
| `NOT_REPRESENTABLE` | the project uses more than CC-6 can hold |

Limits (our choice): 65536 elements in one type, types nested 32 deep, bodies of 65536 characters, 2000 rungs in a
program, 200 elements and 200 groups in a rung, 16 groups of series and parallel inside each other.
