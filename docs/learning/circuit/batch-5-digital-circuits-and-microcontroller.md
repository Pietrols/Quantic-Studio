# Logic, firmware and a debugger

For Peter. Batch 5 of Phase 6: WP-6.35 to 6.37 and 6.39 to 6.42. One drawing to run and change. An Arduino-type chip regulates a voltage:

```
uv run python -m qe_circuit run examples/circuit/firmware-voltage-regulator.json
uv run python -m qe_circuit debug examples/circuit/firmware-voltage-regulator.json
```

## 1. Logic is a diary, not an equation (6.35)

A circuit solver asks "what is the voltage now?" again and again. A logic simulator only writes down when something **changes** and jumps from entry to entry:

```
while the diary has an entry:
    t = earliest entry
    apply all changes at t together
    for each part that reads a changed node: compute, and write its new output into the diary at t + delay
```

*Together* is the important word. Two flip-flops in a row must both take the old value at a clock edge. If one were finished first, the second would see the new value, and a shift register would lose a stage.

**Why more than two levels?** `X` says "I do not know", `Z` says "nobody drives this". A simulator that writes 0 for both hides your forgotten pull-up. Here you see it.

## 2. Where a volt becomes a bit (6.37)

A pin of the ATmega328P reads 0 below 0.3 of the supply and 1 above 0.6. In between it keeps what it had. That gap is **hysteresis**, and it saves you when a slow voltage carries a little noise.

*Work it out:* a 10 kiloohm resistor charges 100 nF from 0 to 5 V. When does the pin read 1? `t = -R C ln(1 - 0.6) = 0.92 ms`. And back to 0 while discharging: `t = -R C ln(0.3) = 1.2 ms`. The solver ends a step exactly there.

## 3. A processor in Python, fast enough (6.39)

The simple way reads one instruction, looks up what it does and does it. That costs a microsecond or more each. The faster way: read a straight piece of the program **once** and write a Python function that does all of it.

```
ldi r24, 5          def piece(cpu):
add r24, r25            a = 5; b = m[25]; y = (a + b) & 255; m[24] = y
                        cpu.s = flags of the last result only
```

Flags that the next instruction overwrites are never computed. The chip alone reaches 11 million cycles per second here, about 0.7 of a real Uno.

**Check a check.** Each instruction ran with random numbers against another simulator. Four answers differed. I did not take a vote: the manufacturer's manual decided, and all four times the other simulator was wrong. A reference is
a witness, not a judge.

## 4. Running ahead and coming back (6.40)

Chip and circuit have separate clocks. Stop them after every cycle and one second takes hours. So the chip runs ahead alone until it needs the outside: to write a pin, or to read one.

But what if somebody presses a key meanwhile? Then the chip was wrong to run on. It kept a copy of its state, returns to it, runs up to the instant of the key, and takes the interrupt there. Nobody sees the
false future, because nothing had left the chip yet.

## 5. The regulator in the example

```
pulse width w  ->  R C filter  ->  voltage  ->  ADC (0 to 1023)  ->  error = 512 - ADC  ->  sum += error,  w = sum / 16
```

That is the integral controller of batch 2, in 20 lines of C. Three choices in it are engineering, not programming:

- **The ADC starts with the pulse.** The voltage ripples by 0.05 V. Measured always at the same place of the ripple, that does not disturb.
- **The sum has a limit.** At start the output cannot follow. Without the limit the sum would grow on and overshoot later. You know this as wind-up.
- **Shifts instead of division.** `sum >> 4` costs a few cycles, a division of 32 bits several hundred.

*Try it:* change `SHARE` from 4 to 2, compile, insert the program again. First predict. The loop gain grows four times, so the natural frequency doubles and the damping halves.

## 6. Stop the world (6.42)

With a real board, a stopped program does not stop the circuit. The motor turns on, the capacitor discharges. Here both stand still, so you can look at a variable **and** at the voltage that belongs to it:

```
> break voltage-regulator.c:25        just before  sum += error
> run
> globals                             error = 512, width = 0
> over
> vars
```

Your program knows no names; the chip holds only bytes. The compiler writes a second book, the debug information: `error` lies at address 0x106 and has two bytes with a sign; address 0xca belongs to line 25. A debugger is a
reader of that book.

**A lesson.** Inside an interrupt routine the call stack was wrong by one byte. The book itself has a mistake there: this compiler saves the flags and does not write it down. I found it because a test asked for the caller
at **every** instruction and not only at one convenient place.

## Questions

1. Two outputs drive one line, one with 1 and one with 0. What level do you see, and what would a real board do?
2. `delay_ms(100)` in the main loop: does it stop the pulses of a timer? Does it stop your answer to a key? What would you use instead?
3. The ADC needs 13 clocks of 8 us. Why can the example only use every second pulse of 64 us?

Answers: 1. `X` with a conflict report; a real pin would drive 60 mA and heat up. 2. The pulses go on, the timer is separate hardware; the key waits unless it uses an interrupt; compare a timer value instead of waiting. 3. 13.5 x 8 = 108 us is longer
than one pulse.
