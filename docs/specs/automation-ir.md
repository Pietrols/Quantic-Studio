# Intermediate representation of PLC programs (IR)

Status: version 1.0.0, built with WP-5.02. Code: `packages/py/qe_plc/src/qe_plc/ir/`. The IR is internal to the engine. It is
plain JSON data, so it can be stored, compared and checked, but it is not a repository contract.

## 1. Why it exists

Text, ladder, block diagrams and charts are four ways to write one program. Each gets a front end that writes IR; one check
and one machine serve them all. A rule such as "INT never wraps" is then written once.

```
quantic-st-0.1 text --> existing parser --> from_subset --+
quantic-st-1.0 text --> (WP-5.05)       ------------------+--> load_ir (full check) --> Machine --> scans with working
ladder, blocks, charts --> (later)      ------------------+
```

## 2. Document

| Field | Meaning |
| --- | --- |
| `ir_version` | a version that is not listed as supported is refused with `IR_VERSION` |
| `profile` | capability profile of the program |
| `source_sha256` | fingerprint of the source |
| `unit` | name, `variables` and `body` |

Every operation has `op`, `id` and `span`. `span` is `[line, column, end line, end column]` in the source. `id` is the path to
the node, for example `Main/0/branches/1/condition`. Spaces, comments and line breaks do not change it; a statement inserted
above does. The body list is the execution order.

| Statement | Fields |
| --- | --- |
| `assign` | `target`, `value`, `text` |
| `if` | `branches` (`condition`, `text`, `body`), `otherwise` or null |
| `call_block` | `instance`, `inputs` that the program gives, `omitted` inputs with the rule for each |

| Expression | Fields |
| --- | --- |
| `const`, `load`, `output` | a value, a variable, an output of a block |
| `convert`, `neg`, `not` | `value` |
| `add sub mul div mod pow`, `eq ne lt gt le ge`, `and or xor` | `left`, `right`, both of one type |

## 3. Rules

1. **Types are explicit.** Both sides of an operator have the same type. A front end writes a `convert` node where the language
   mixes types. The subset rule "REAL is calculated in binary64 and rounded to binary32 when stored" is therefore visible in
   the IR and needs no switch in the machine.
2. **Given and omitted inputs are told apart.** `omitted` names each input that the call leaves out, and the rule for it. In
   `quantic-st-0.1` the rule is `default_value`.
3. **Nothing is skipped.** An unknown operation gives `IR_UNKNOWN_OPERATION` with its line and column before the first scan.
4. **The check trusts nobody.** `load_ir` verifies every field, name, type and value again, also for a document that our own
   front end wrote.
5. **Both sides of AND and OR always run,** so a division by zero on the right is never hidden.
6. **Nothing wraps.** An integer or TIME result outside its type stops the run.

## 4. Evidence

- All 42 programs of WP-5.00 give the stored trace, bit for bit, or the stored fault at the same line and column.
- 1200 random programs give the same trace or fault as the first engine. About a third run to the end; the others stop on
  faults of 7 kinds.
- Each field of a document was replaced by seven wrong values (2835 documents). Each was refused, or ran without a crash.

The first engine stays the product engine for `quantic-st-0.1` until the integration step.
