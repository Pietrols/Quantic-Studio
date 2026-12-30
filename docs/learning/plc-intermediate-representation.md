# The intermediate representation: one engine for every PLC language

## The idea

You know that a rung and a line of Structured Text can say the same thing:

```
--| Start |--+--| /Stop |--( Run )--        Run := (Start OR Run) AND NOT Stop;
--|  Run  |--+
```

If each language had its own engine, the same program could behave differently in each. So every language is first translated
into one common form, the intermediate representation (IR), and one engine runs that form. Compilers for C and Python work
the same way.

## Pseudocode

```
text   = read program
tokens = split text into words, each with line and column
tree   = arrange words by the grammar
ir     = write one explicit operation for each step, with its type and its place in the text
check(ir)                       every name, type and operation must be known
steps  = turn each operation into a small function
repeat each scan:
    copy inputs, run steps in order, copy outputs, advance the clock
```

## What "explicit" means

`Speed := N * 0.1;` looks like one step. It is four:

| Step | Operation | Type |
| --- | --- | --- |
| 1 | load N | INT |
| 2 | convert to 64-bit real | LREAL |
| 3 | multiply by 0.1 | LREAL |
| 4 | convert to 32-bit real and store | REAL |

Step 4 matters. The number 0.1 has no exact binary form. In 32 bits it is

$$0.1_{32} = 0.100000001490116\ldots \qquad |e| \le 2^{-24}\,|x|$$

so `Speed = 0.1` can be FALSE straight after `Speed := 0.1`. This is why you compare reals with a band, not with `=`.

## Why check the IR when our own code wrote it?

A program is also stored, copied and one day written by an editor or an AI. A damaged file must not start a motor. The check
refuses anything it does not know. The worst answer an engine can give is to skip one instruction and carry on as if nothing
happened, because the result still looks normal.

## How we know the new engine is right

We did not trust reading the code. We let both engines run the same programs and compared every value of every scan:

1. the 42 frozen programs;
2. 1200 programs written by a random generator, including wrong ones.

One difference between two engines shows a fault in one of them. No difference shows that they agree, not that both are
right. That is why WP-5.00 also has 13 answers worked by hand.

## What it found

`X := 32768;` was accepted for an INT, whose largest value is 32767. The old check allowed 32768 because `-32768` is legal and
is read as a minus sign and then 32768. Now 32768 is accepted only directly behind a minus sign.

## Try it

```python
import json
from qe_plc.ir import build_subset

ir = build_subset("PROGRAM P VAR N : INT; S : REAL; END_VAR S := N * 0.1; END_PROGRAM")
print(json.dumps(ir["unit"]["body"][0], indent=2))
```

Find the four steps of the table.
