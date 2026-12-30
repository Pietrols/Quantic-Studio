# Functions, function blocks and the scan budget

## Two kinds of building block

A **function** is a formula: the same inputs always give the same answer. It remembers nothing.

A **function block** is a device: it has a memory, so its answer also depends on the past. A timer, a counter and a motor starter
are function blocks. You buy one design and install it many times; every installed one is an **instance** with its own memory.

| Question | Function | Function block |
| --- | --- | --- |
| Convert raw counts to kPa? | yes | |
| Count starts of a pump? | | yes |
| Two pumps, one design? | | two instances |

## Pseudocode of a call

```
call block C1(Up := Button, N => Total):
    copy Button into C1.Up          input: a copy
    run the statements with the memory of C1
    copy C1.N into Total            output: a copy, at the end
    leave everything else in C1     so the next scan continues here
```

## Three ways to pass a value

| Way | What the block gets | Use it for |
| --- | --- | --- |
| input `:=` | a copy | settings and signals |
| output `=>` | gives a copy back | results |
| in-out | your variable itself | one shared total, a large structure |

With an in-out both sides look at the same box. That is powerful and it can surprise you: call `F(X := A, Y := A)` and X and Y are
one variable. If F does `X := X + 1; Y := Y * 10;` with A = 4, then A becomes (4 + 1) * 10 = 50.

## The omitted input

`C1();` gives no inputs. The block then works with the values of its last call, like a panel where nobody touched the switches.
A function has no memory, so an omitted input takes its initial value.

## Why loops need a budget

A PLC must finish its scan. If one statement takes $t_s$ and a loop makes $n$ turns of $m$ statements, the loop adds

$$t = n\,m\,t_s$$

With 1 microsecond for each statement, 10,000 turns of 5 statements add 50 ms, and your 10 ms task is lost. A loop that waits for an
input never ends at all: inputs are copied once, before the statements, so inside the scan the input **cannot** change.

```
WHILE NOT Door_Closed DO ; END_WHILE;     // wrong: waits for ever
IF Door_Closed THEN Step := 2; END_IF;    // right: look again in the next scan
```

Our engine stops such a program after 1,000,000 statements and shows the line. A real controller trips its watchdog and stops the
machine.

## Try it

```python
from qe_plc.ir import run_ir
from qe_plc.st import build

text = """
FUNCTION_BLOCK Counter
VAR_INPUT Up : BOOL; END_VAR VAR_OUTPUT N : INT; END_VAR VAR Old : BOOL; END_VAR
IF Up AND NOT Old THEN N := N + 1; END_IF;
Old := Up;
END_FUNCTION_BLOCK
PROGRAM P VAR_OUTPUT A, B : INT; END_VAR VAR One, Two : Counter; Clock : BOOL; END_VAR
Clock := NOT Clock;
One(Up := Clock, N => A);
Two(Up := TRUE, N => B);
END_PROGRAM"""
for scan in run_ir(build(text), period_ms=10, duration_ms=60)["scans"]:
    print(scan["scan"], scan["outputs"])
```

Before you run it, write down A and B for six scans. Then remove the line `Old := Up;` and predict again.
