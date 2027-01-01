# Proposal CC-25: ladder programs and analog channels

Status: **approved by Peter on 2027-01-01, both parts. Built with WP-5.49.**

| Contract | Before | After | Used by |
| --- | --- | --- | --- |
| `automation/project` | 1.0.0 | 1.0.0 or 1.1.0 | WP-5.16 and 5.10 (ladder), 5.14, 5.41 and 5.15 (analog channels) |

Two optional additions. Nothing is removed or renamed. `automation/diagram`, `automation/capability-profile`, the studies, the circuit
contracts of Phase 6 and all power contracts do not change. The parts and their fields are in `docs/contracts/automation-v1.md`.

## Versions

- A project that uses neither part stays 1.0.0, valid, with the same identity and the same results.
- A project that uses one of them needs 1.1.0. With 1.0.0 it is refused, so the version never says less than the document needs.
- A copy of the program from before this change refuses 1.1.0 by its version instead of reading it wrong.
- A 1.1.0 document that no longer uses the parts is still valid: nobody has to lower the number after deleting the last rung.

## Examples

```json
{"language": "ld", "rungs": [
  {"id": "r1", "comment": "Start, and hold until stop",
   "condition": {"series": [
     {"parallel": [{"id": "e1", "contact": "open", "operand": "Start"}, {"id": "e2", "contact": "open", "operand": "Coil"}]},
     {"id": "e3", "contact": "closed", "operand": "Stop"},
     {"id": "e4", "contact": "open", "operand": "OverloadOk"}]},
   "outputs": [{"id": "e5", "coil": "normal", "operand": "Coil"}]},
  {"id": "r2",
   "condition": {"series": [
     {"id": "e6", "contact": "open", "operand": "Coil"},
     {"id": "e7", "block": "FbTimer", "power_in": "IN", "power_out": "Q", "arguments": {"PT": "T#200ms"}}]},
   "outputs": [{"id": "e8", "coil": "set", "operand": "Fault"}]}]}
```

```json
{"id": "ch1", "name": "Tank level", "direction": "input", "signal": "analog", "tag_id": "t-level",
 "scaling": {"raw_low": 0, "raw_high": 27648, "low": 0.0, "high": 5.0, "unit": "m"},
 "limits": {"under": -500, "over": 28000, "answer": "last"},
 "filter_ms": 500, "deadband": 0.01, "stale_after_ms": 2000, "quality_tag_id": "t-level-ok"}
```

The numbers are examples. They belong to no particular card.

## Choices worth knowing

1. **Rungs are data, operands are text.** The picture of a rung is a tree, so it is stored as one. What stands at a contact is a short
   Structured Text expression, so types, units and messages are the same in both languages.
2. **No positions.** The order of the lists is the order of execution. A drawing that could say something else than the program would be
   a second source of truth.
3. **Every contact, block, coil and rung has an ID.** Messages, breakpoints and power flow point at it.
4. **No hidden memory.** An edge contact of other makers keeps the last value somewhere. Here it is a block with a name.
5. **No default thresholds.** Cards differ in their raw numbers and in the currents that they call a broken wire. An empty field means
   that nothing is checked, and the user sees that it is empty.
6. **Scaling and tag say the same unit.** One of them alone could be wrong for years without a message.
7. **Stored is not running.** Until the packages above exist, a project with these parts is refused when it should run.

## Not in this version

Jumps, labels, master control, several power rails, edge contacts, function calls drawn as boxes, and import from other tools.
