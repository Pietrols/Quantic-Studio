# PLC data types: why numbers go wrong

## The idea

A PLC variable is a box with a fixed number of bits. The type says how many bits, and how to read them. The same 16 bits can
mean three things:

| Bits | WORD | UINT | INT |
| --- | --- | --- | --- |
| 1111 1111 1111 1111 | 16#FFFF | 65535 | -1 |

This is why a raw value from an analog card can look absurd: nothing is broken, the box is read with the wrong type.

## Two's complement

With $n$ bits, a signed number is

$$x = -b_{n-1}\,2^{n-1} + \sum_{i=0}^{n-2} b_i\,2^i \qquad -2^{n-1} \le x \le 2^{n-1}-1$$

For INT, $n = 16$ and the range is -32768 to 32767. The top bit counts negative. So 32767 + 1 gives the bits 1000...0, which
read as -32768. That is **wrapping**.

## Why our engine stops instead of wrapping

Picture a totaliser on a flow meter, INT, at 32767 litres. One more litre and a wrapping PLC shows -32768. A pump
interlock `Total < 1000` is suddenly true. Our engine stops the run and names the line. In a simulator that is what you want:
you find the fault at your desk and not on the plant. Remember that your real controller may wrap.

## The operands decide

```
VAR I : INT := 300; D : DINT; END_VAR
D := I * 200;        // stops: 60000 does not fit INT
D := I * DINT#200;   // 60000
```

The multiplication happens first, in the type of its operands. Only then does the result go to D. A bigger box at the end does
not help if the small box overflowed on the way. This is one of the most common faults in PLC programs that scale analog values.

## Reals are not exact

REAL has 24 significant bits, about 7 digits. Whole numbers are exact up to $2^{24} = 16\,777\,216$. Beyond that, adding 1 can do
nothing:

$$16\,777\,216 + 1 \rightarrow 16\,777\,216$$

A REAL totaliser therefore stops counting without any alarm. Use LREAL ($2^{53}$) or a whole number type for totals.

## Rounding

`REAL_TO_INT(2.5)` is 2 and `REAL_TO_INT(3.5)` is 4: a tie goes to the even number. Rounding ties always up would push a long sum
of rounded values upwards; with this rule the errors cancel. Vendors differ on ties, so never let a trip point depend on one.

## Check it yourself

1. Work out by hand: `D := I * 200000;` with I an INT. Does it stop? (The literal does not fit INT, so what is the common type?)
2. Then run it:

```python
from qe_plc.ir import run_ir
from qe_plc.st import build

text = "PROGRAM P VAR_OUTPUT D : DINT; END_VAR VAR I : INT := 300; END_VAR D := I * 200000; END_PROGRAM"
print(run_ir(build(text), period_ms=10, duration_ms=10)["scans"][0]["outputs"])
```
