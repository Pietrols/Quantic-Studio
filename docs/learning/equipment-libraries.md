# Equipment libraries

In the workbench: Library, Shipped types in the project tree, or the button From library in the Data Manager. Files: `libraries/power/*.json`. Checked and read by `qe_core.library`.

## Why types?

You buy a cable by the drum and use it in twenty places. If each place held its own copy of R and X, one correction would mean
twenty edits. So the data sits in a type, and each cable points at it.

There are two shelves:

| Shelf | Who changes it |
| --- | --- |
| Shipped library | nobody in a project. Every entry names its table and page or its program |
| Project types | you. A copy from the library is yours to change |

Copying matters: when a later version of the library corrects a value, your old study still gives its old result. Its description
keeps the source.

## What is in it

- 166 mine cables from Information Circular 9258 of the US Bureau of Mines (1990): trailing and feeder cables from 2 to 25 kV. These are the
  cables of shovels, draglines and drills.
- 67 common European lines, cables and transformers from pandapower 3.5.6.

## Two traps

**Frequency.** The mine cables were measured for 60 Hz. Reactance and susceptance grow with frequency:

    X = 2 pi f L,   B = 2 pi f C,   so X(50 Hz) = X(60 Hz) x 50 / 60

The library converts them when your grid has 50 Hz, and says so in the description. Resistance stays: at these sizes the skin effect is small.

**Temperature.** The tables give R of a warm conductor. We store R at 20 degC, as network v1 asks:

    R20 = R(theta) / (1 + 0.004 (theta - 20))

and the temperature of the table as the temperature in operation, so load flow gives the table value back.

## Add your own

Copy an entry in the workbench and change it. To extend the shipped library, add an entry with its source to a file
in `libraries/power` and run the tests: each entry must be valid as a type of the network contract.
