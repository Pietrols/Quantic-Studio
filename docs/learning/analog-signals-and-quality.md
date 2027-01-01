# Analog signals, and how a program knows that a number is true

A level switch says yes or no. A level transmitter says "2.5 m". That is more information, and one more way to be wrong: a switch with a broken wire says no, a transmitter with a broken wire
still gives you a **number**. This note follows a number from the sump into the program.

Open the example `examples/automation/plc_level` beside it.

## 1. What the card sees

The transmitter does not send metres. It sends a current, for example 4 mA for an empty and 20 mA for a full range. The card of the controller measures the current and gives the program a whole number, the **raw value**.
Which number belongs to which current is a property of the card. It is in its data sheet, and two cards differ.

In the example one count is one microampere, so 4 mA is 4000 and 20 mA is 20000.

## 2. Two points make a line

You know two points: 4000 is 0 m, 20000 is 4 m. The rest is the straight line through them:

$$y = y_0 + (x - x_0)\,\frac{y_1 - y_0}{x_1 - x_0}$$

By hand for a raw value of 14000:

$$y = 0 + (14000 - 4000)\cdot\frac{4 - 0}{20000 - 4000} = 10000 \cdot 0.00025 = 2.5\ \text{m}$$

Check your scaling always with three values: both end points and the middle. 12000 must give 2 m. Many wrong scalings are right at one end.

The line may fall. A distance sensor above the sump gives a small number for a high level. Then `low` is larger than `high`, and the same formula holds.

## 3. Why 4 mA and not 0

Take the same formula for a current of 0:

$$y = (0 - 4000)\cdot 0.00025 = -1\ \text{m}$$

A level of -1 m does not exist. So we can **see** that the wire is broken. This is the idea of a **live zero**: the smallest honest signal is not zero, so zero means trouble. With 0 to 20 mA an empty sump and a broken wire look the same.

But the program only sees it if somebody looks. In the example, without a limit, -1 m is below the stop level. The pump stops, everything looks normal, and the sump overflows at night. So give the channel a limit: bad below 3000.

Where exactly? Above what a broken wire gives, below what a healthy transmitter at the bottom of its range gives. Many transmitters go a little below 4 mA on purpose. The data sheets of your transmitter and your card decide, so the page does not fill in a number for you.

## 4. Value and quality belong together

After the limit there are two things:

```text
LT101_Level   the value
LT101_Good    TRUE while you may believe it
```

When the value is bad, the tag still needs some number. You choose: the last good one, one end of the range, or a number of your own. Ask: **which wrong number does the least harm?** For a pump that must not run dry, "low" is better than "last". For a tank that must not overflow, "high" is.

Better still, let the program decide:

```text
IF NOT LevelOk THEN
  Run := FALSE;              // first: do I know the level at all?
ELSIF Level >= StartAt THEN
  Run := TRUE;
ELSIF Level <= StopAt THEN
  Run := FALSE;
END_IF;
```

The order matters. The question about the quality comes first. Common mistake: to make the quality tag, show it on a screen, and never use it in the logic.

Look at what happens when the wire is repaired with the level at 2.5 m: the pump does **not** start again, because 2.5 m is between the two levels. That is a decision of this program. Is it the right one for your plant? Nobody but you can answer that.

## 5. The filter, and what it costs

The surface of the sump has waves, so the value trembles. A first order filter calms it. Its rule: the speed of the output is proportional to the distance that is left.

$$\tau\,\frac{dy}{dt} + y = x \qquad\Longrightarrow\qquad y(t) = x + (y_0 - x)\,e^{-t/\tau}$$

After $1\tau$ 63 % of a step have arrived, after $2\tau$ 86 %, after $3\tau$ 95 %, after $5\tau$ 99 %.

It is the same equation as a capacitor behind a resistor, with $\tau = RC$. You know it already.

Now the price. In the example the level jumps at 1000 ms from 2.0 to 3.2 m, $\tau$ is 500 ms, and the pump starts at 3.0 m. When does the program see 3.0?

$$3.2 - 1.2\,e^{-t/500} = 3.0 \;\Rightarrow\; e^{-t/500} = \tfrac{1}{6} \;\Rightarrow\; t = 500\,\ln 6 = 896\ \text{ms}$$

The scan at 1900 ms is the first one after 1896 ms, and its output counts at 2000 ms. Run the study: `PumpRun` rises at 2000 ms. **A filter buys calm and pays with time.** For a level nobody minds. In a trip or inside a fast control loop it can be the fault itself.

Two more things:

- A filter in the program runs once per scan and uses an approximation, so its behaviour changes when you change the scan time. The channel here uses the exact solution above, so it does not.
- After a broken wire the filter must not start from the old value. It would walk for seconds through levels that never existed. Here it starts again at the first good value.

## 6. Deadband

A deadband passes a change on only when it is large enough: at 0.05 m, a new value goes on when it differs by 5 cm or more from the last one that went on. It keeps trends and networks quiet. The cost: the value in the program can be wrong by nearly the deadband, all the time. Filter against noise, deadband against traffic.

A slow rise still passes, because the difference is taken from the last value that was **passed on**, not from the last one seen.

## 7. The quiet failure

A wire that breaks gives a strange number. A network that stops gives **no** number, and the last one stays in the tag: 3.5 m, perfectly believable. That is the more dangerous failure, because nothing looks wrong.

The only way to see it is the clock: no new value for 3000 ms means stale. Run "No new values arrive". The sump is nearly empty from 2500 ms on. The pump stops at 5100 ms. In between it ran on a number that was no longer true. Choose the stale time from the plant: how long may the pump run on an old number?

## Try it

1. Turn `limits` off and run "The wire breaks" again. Which tag would have told the operator?
2. Change the filter to 2000 ms. Calculate first when the pump starts, then run.
3. Set the answer to `low` and take `LevelOk` out of the program. Does the pump still stop? Which of the two programs do you prefer, and why?

## Limits of this model

Raw values are exact here. Real cards round to their resolution, have an error of their own, and read one channel after another. Nothing in this page is a safety function. Protection against dry running needs a device that does not depend on this program.

Sources: Bentley, *Principles of Measurement Systems*, 4th ed. 2005: straight line, equation 2.1, pp. 9 to 10; first-order element, equation 4.5, p. 52; live zero, p. 228. The rules of a run: `docs/specs/controller-channels.md`.
