# Intermediate representation of PLC programs (IR)

Status: version 2.2.0. WP-5.02 built 1.0.0 for the first subset, WP-5.05 added types, WP-5.06 program units, calls and loops, and
WP-5.07 the instruction library and warnings.
The engine reads the newest version only: no older document was ever stored in a project. Code: `packages/py/qe_plc/src/qe_plc/ir/`. The IR is internal to the engine. It is
plain JSON data, so it can be stored, compared and checked, but it is not a repository contract.

## 1. Why it exists

Text, ladder, block diagrams and charts are four ways to write one program. Each gets a front end that writes IR; one check
and one machine serve them all. A rule such as "INT never wraps" is then written once.

```
quantic-st-0.1 text --> existing parser --> from_subset --+
quantic-st-1.0 text --> st.parser ----> st.build ---------+--> load_ir (full check) --> Machine --> scans with working
ladder, blocks, charts --> (later)      ------------------+
```

## 2. Document

| Field | Meaning |
| --- | --- |
| `ir_version` | a version that is not listed as supported is refused with `IR_VERSION` |
| `profile` | capability profile of the program |
| `source_sha256` | fingerprint of the source |
| `types` | enumerations and structures, with their start values |
| `units` | program units by name in capitals: `variables` and `body` |
| `entry` | the program to run |
| `warnings` | `code`, `message`, `unit`, `span`: the program runs, but rarely as intended |
| `step_limit` | statements and turns that one scan may run, or null |

Every operation has `op`, `id` and `span`. `span` is `[line, column, end line, end column]` in the source. `id` is the path to
the node, for example `Main/0/branches/1/condition`. Spaces, comments and line breaks do not change it; a statement inserted
above does. The body list is the execution order.

| Statement | Fields |
| --- | --- |
| `assign` | `target` (a place), `value`, `text` |
| `if` | `branches` (`condition`, `text`, `body`), `otherwise` or null |
| `case` | `selector`, `text`, `branches` (`labels`, `body`), `otherwise` |
| `for` | `target`, `start`, `end`, `step` or null, `text`, `body` |
| `while`, `repeat` | `condition`, `text`, `body` |
| `exit`, `continue`, `return` | |
| `call_block` | `instance` (a place), `text`, and the arguments below |
| `evaluate` | `value`, a function call whose result is not used |

| Expression | Fields |
| --- | --- |
| `const`, `load` | a value; the value of a place |
| `call` | `unit` and the arguments below |
| `function` | `name` and `arguments`, a function of the library |
| `convert`, `neg`, `not` | `value` |
| `mul_time`, `div_time` | TIME scaled by a whole number |
| `add sub mul div mod pow`, `eq ne lt gt le ge`, `and or xor` | `left`, `right`, both of one type |

Arguments of a call: `inputs` (`name`, `value`), `omitted` (`name`, `rule`), `in_outs` (`name`, `place`) and `outputs` (`name`, `target`).

A **place** says where a value lives: `variable`; `index` with `base` and `indices`; `field` with `base` and `field`. A type is a
name such as `INT`, or `{"string": 20}`, `{"array": [[1, 10]], "of": "REAL"}`, `{"enumeration": "MODE"}`, `{"structure": "LIMITS"}`,
`{"block": "TON", "library": "quantic-0.1"}`, `{"unit": "COUNTER"}`.

## 3. Rules

1. **Types are explicit.** Both sides of an operator have the same type. A front end writes a `convert` node where the language
   mixes types. The subset rule "REAL is calculated in binary64 and rounded to binary32 when stored" is therefore visible in
   the IR and needs no switch in the machine.
2. **Given and omitted inputs are told apart.** `omitted` names each input that the call leaves out, and the rule for it. In
   `quantic-st-0.1` the rule is `default_value`; for a block of `quantic-iec-1.0` or of the program it is `previous_value`, for
   a function `initial_value`.
3. **Nothing is skipped.** An unknown operation gives `IR_UNKNOWN_OPERATION` with its line and column before the first scan.
4. **The check trusts nobody.** `load_ir` verifies every field, name, type and value again, also for a document that our own
   front end wrote.
5. **Both sides of AND and OR always run,** so a division by zero on the right is never hidden.
6. **Nothing wraps.** An integer or TIME result outside its type stops the run.
7. **An input value must fit its declared type** in both engines: whole numbers and TIME in range, REAL finite and rounded to
   binary32. Otherwise the run is refused with `INPUT_EVENT`. (Before WP-5.05 the first engine accepted any whole number for an
   INT input. Stored projects have BOOL inputs only, so none is affected.)

8. **Every program ends.** Units never call themselves, the deepest chain of calls holds at most 330 nodes, and `step_limit` bounds
   the loops.

## 4. Evidence

- All 42 programs of WP-5.00 give the stored trace, bit for bit, or the stored fault at the same line and column.
- 1200 random programs give the same trace or fault as the first engine. About a third run to the end; the others stop on
  faults of 7 kinds.
- Each field of two documents, one of them with arrays and structures, was replaced by seven wrong values. Each was refused, or
  ran without a crash.

The first engine stays the product engine for `quantic-st-0.1` until the integration step.
