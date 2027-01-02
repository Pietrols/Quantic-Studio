# Digital circuits and the microcontroller (WP-6.35 to 6.37, 6.39 to 6.42)

## 1. Levels and time (6.35)

A digital node has a level of IEEE 1164: strong `0 1 X`, weak `L H W` behind a resistor, `Z` nobody drives, `U` not set since the start. The ninth of that standard, "does not matter", is for tables and never a level of a node.
Strong beats weak, weak beats nobody, two strong opposites give `X` and the report `BUS_CONFLICT`. An input reads `L` as 0, `H` as 1 and everything else as unknown.

Time is a whole number of picoseconds, so 0.1 us added a million times is still exact. One instant runs in turns:

```
turn    all changes that are due at this instant take effect together
        every part that reads a changed node computes its outputs
        outputs without delay make the next turn of the same instant; others are planned for later
```

- Parts are asked in the order of their names, so the same model always gives the same events.
- **Inertial** delay: a pulse shorter than the delay of a gate disappears, and the result counts it in `pulses_swallowed`. **Transport** delay: every pulse arrives.
- 10,000 turns at one instant end the run with `ENDLESS_LOOP` and the names of the parts in the loop.
- A run may last 50 million events (`EVENT_LIMIT`).

## 2. Logic library (6.36)

Gates with 1 to many inputs, tri-state buffer, pull resistors, clocks and patterns; D, JK and T flip-flops, latch, counter, register, shift register; decoder, multiplexer, adder, comparator; ROM and RAM;
seven-segment decoder and display, lamp. `python -m qe_circuit blocks NAME` lists the fields.

An unknown input gives an unknown output only where it matters: an AND gate with one 0 stays 0. A flip-flop with setup and hold times reports `SETUP_TIME`, `HOLD_TIME` and `PULSE_WIDTH` with instant
and shortage, and its output becomes `X`. Delays are fields and 0 by default; no times of products are built in.

## 3. Between logic and circuit (6.37)

| Part | Does |
| --- | --- |
| `logic_pin` | output: a voltage behind a resistance, with an edge time; input: compares its voltage with two thresholds |
| `signal_to_logic`, `logic_to_signal` | the same for lines of a control drawing |

Between the thresholds the old level stays. Before there is an old level it is unknown. The circuit solver treats a crossing as an event: the step ends on it, the logic runs at that instant, and the circuit goes on with
the new outputs. The digital part never runs ahead of an instant that the circuit has not reached. After a level changes, both values of the instant are recorded.

`family="atmega328p"` takes thresholds 0.3 and 0.6 of the supply, 45 ohm low, 40 ohm high and 35 kiloohm pull-up. These are the limits of the data sheet at 5 V and 20 mA, so a typical pin is a little stronger. Every
number can be replaced. Left out: supply current of the logic, input current, protection diodes.

## 4. ATmega328P (6.39, 6.40)

**Core.** Every instruction of the device with the cycles of the manual (`spm` and `break` only as a report), 32 KB flash, 2 KB memory, 1 KB EEPROM. Runs of instructions without a branch or a peripheral are translated into one Python function.
`python -m qe_circuit firmware FILE` turns a HEX or ELF file into the lines of the field `program`. The program is thus a part of the model and of its hash.

**Peripherals, all in clock cycles.** Ports with pull-up and synchroniser, external and pin-change interrupts, timers 0, 1 and 2 in every mode with their outputs and input capture, USART (5 to 9 bits, parity, double speed), SPI
as master, two-wire interface as master, ADC with automatic start, EEPROM with its times, watchdog, sleep modes, reset sources.

**How it stays in time with the circuit.** The chip runs ahead by itself until the next instruction or event that involves the outside. There it waits until the circuit arrives. When an input that it listens to changes before that, it
goes back to its last known state and runs up to the change. So an interrupt comes at the right cycle, and long calculations cost nothing extra.

**Reported when a program uses it, because it is not modelled:** SPI and two-wire slave, several masters, synchronous USART, timer 2 on a crystal, analog comparator, temperature sensor in the chip, writing the flash, changing the clock divider,
boot section. Also reported: an instruction that does not exist, an address outside the memory, an open input that is read, a result of the ADC without a reference, `ICR1` written before its mode.

Not modelled and not reported: brown-out, tolerance and temperature drift of the clock, noise and error of the ADC, supply current.

**Four differences to avr8js 0.21.2**, all settled by the instruction set manual: the half carry of additions and subtractions, the same flag after `sbiw`, which leaves it alone, the zero flag of `fmulsu`, and `cbi`, which takes 2 cycles. The tests
check these four by whole-number arithmetic written from the manual instead.

## 5. Virtual parts (6.41)

Key with bounce, keypad, LED, character display with two lines, servo, stepper, ultrasonic distance sensor, temperature sensor, serial terminal, two-wire memory; `converter motor_driver` for a full bridge with logic inputs.

A line of the keypad may lie at a pin of the circuit, for example with a resistor as its pull-up. A firm digital level on the joined lines decides; without one the voltage at the pin does. A key that joins two wires of the circuit with different voltages is not worked out and told as `KEY_IN_THE_CIRCUIT`: the keypad carries levels, no current, so use `push_button` there.
They check their partner as a real part would: `DISPLAY_BUSY`, `SERVO_PULSE`, `STEP_LOST`, `TRIGGER_SHORT`, `FRAME_ERROR`, `PARITY_ERROR`, `WRITE_ADDRESS`.
What they show is in the result under `values.logic.displays`, each entry with its time.

## 6. Debugger (6.42)

```
python -m qe_circuit debug MODEL [--part ID] [--commands "break main; run; vars"]
```

Breakpoints by `file.c:line`, function or byte address; one instruction, one line (into or over a call), end of the function, pause; registers, memory, EEPROM, flash; local and global variables with structures and
arrays; call stack, also inside interrupt routines. Source lines and variables need an ELF file compiled with `-g`. A HEX file gives addresses only.

The program stops **before** the instruction, and the simulation stops with it, so the circuit stands still. Every stop adds one time step to the circuit solution. The curve is the same within the tolerance of the solver, but
not bit for bit. Without a debugger nothing changes.

Looking has no side effects: reading a data register here does not clear a flag, as it would for the program.

A variable without a value says why: the compiler removed it, or it is not set at this place. It is never guessed. Debug information of versions 2 to 5 of the DWARF standard is read; only version 4 of avr-gcc 7.3.0 was tested.
