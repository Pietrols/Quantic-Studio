# The command window (WP-6.20)

Run a program: `python -m qe_circuit script FILE.qm --model NAME=MODEL.json --out FOLDER`. Text goes to the terminal, plots become SVG files.

## Language

| Part | Written as |
| --- | --- |
| values | numbers (complex with `i` or `j`), true and false, texts in quotes, matrices `[1 2; 3 4]`, ranges `a:step:b` |
| indices | from 1, `end`, `:`, a matrix of true and false; `x(3) = 5` lets x grow with zeros |
| operators | `+ - * / \ ^ '`, with a dot by element, comparisons, `& \| && \|\| ~` |
| statements | `if elseif else`, `for`, `while`, `break`, `continue`, `return`, `function [a, b] = name(x, y) ... end` |
| functions as values | `@sin`, `@(x) k*x^2`; other variables keep the value of that moment |
| comments | from `%` to the end of the line, `...` continues a line |

A statement without a semicolon shows its result. `help` lists the commands, `help('margin')` explains one. The list comes from the program
itself, so it cannot be out of date. A name that is not known is refused with the nearest names.

**Differences to a well-known product that a reader may expect:** a matrix index makes a copy at once; there are no cells, classes,
global variables, files, or evaluation of text; a structure can be read but not built; commands without brackets take no words behind them.

## Limits

A program has 30 s and 2 000 000 steps. A step is a statement, a turn of a loop or a part of an expression. Matrices have at most
4 000 000 elements, work that grows with the cube of the size takes matrices up to 1000 by 1000, a system has at most 300 states, all
variables together at most 512 MB, all text 200 000 characters, and functions call each other at most 60 deep. One single operation at a size limit
can run a few seconds past the time limit, because it cannot be stopped half way.

There is no way from the language to Python, files or the network. The parser produces a tree of known node kinds; a name is a variable,
a function of the program or an entry of the fixed table of commands.

## Systems

`tf('s')` is a step on the way: `(s + 2) / (s^2 + 3*s + 5)` is a system, `s` alone is not and says so when it is used as one. Factors are never
cancelled without being asked; `minreal` does it. A dead time (`delayed`) stays exact in frequency responses, margins and step responses;
closing a loop around it needs `pade` or a drawn model.

`pidtune`, `lead`, `lag`, `place` and `lqr` give proposals. Nothing writes into a drawn model.
