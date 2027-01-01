# PID in a controller: from an equation to statements

Nearly every control loop in a plant is a PID, and most of them are only PI. This note builds one, step by step, and shows what goes wrong on the way. Open the example
`examples/automation/plc_control` beside it, and the unit `PID`: every statement of the block is there to read.

## 1. The job

A tank. Consumers take water out, a valve lets water in. You want the level at 1 m. Three names:

- setpoint $r$: what you want,
- measured value $y$: what you have,
- error $e = r - y$.

The controller looks at $e$ and moves the valve, $u$.

## 2. Three ideas, three parts

**P, the present.** The larger the error, the more valve: $P = K e$. Simple, and not enough. The consumers take 4 l/s, so the valve must stand at 40 %. P alone gives 40 % only when there is an error, so an error stays for ever.

**I, the past.** Add up the error over time: $I = \dfrac{K}{T_i}\int e\,dt$. As long as there is an error, I moves. It stops only when the error is zero. That is how the 40 % are found without an error. $T_i$ has a meaning: after the time $T_i$ with a constant error, I has done as much again as P did at once.

**D, the trend.** Where is it going? $D = K T_d \dfrac{de}{dt}$. It brakes before the setpoint is reached. It also loves noise: a small quick tremble has a large derivative. So D is filtered, and most loops leave it out.

$$u = K\left(e + \frac{1}{T_i}\int e\,dt + T_d\frac{de}{dt}\right)$$

Two improvements that real controllers have:

- D looks at $-y$ and not at $e$. Otherwise a step of the setpoint would give a kick.
- P looks at $b\,r - y$ with a weight $b$ between 0 and 1. A smaller $b$ makes setpoint steps softer. It does not change how disturbances are treated.

## 3. From the equation to a statement

A controller cannot integrate. It wakes up every $h$ seconds, looks, calculates and sleeps again. So the area under $e$ is made of strips:

```text
backward:   I := I + K * h / Ti * e            strip as high as its right side
forward:    I := I + K * h / Ti * eOld         strip as high as its left side
Tustin:     I := I + K * h / Ti * (e + eOld) / 2    a trapezium
```

By hand, for $e = t$ from 0 to 4 s, $h$ = 1 s, $K/T_i$ = 1: the true area is 8. Backward gives 1 + 2 + 3 + 4 = 10, forward 0 + 1 + 2 + 3 = 6, Tustin 8. With small steps nobody sees the difference.

**A full step by hand.** A process that adds up, $y_{k+1} = y_k + u_k$ with $h$ = 1 s, and $K$ = 0.5, $T_i$ = 4 s, $r$ = 1:

| k | y | e | P = 0.5 e | I | u = P + I |
| --- | --- | --- | --- | --- | --- |
| 0 | 0 | 1 | 0.5 | 0 (first call: no strip yet) | 0.5 |
| 1 | 0.5 | 0.5 | 0.25 | 0 + 0.125 · 0.5 = 0.0625 | 0.3125 |
| 2 | 0.8125 | 0.1875 | 0.09375 | 0.0625 + 0.0234 = 0.0859 | 0.1797 |
| 3 | 0.9922 | 0.0078 | 0.0039 | 0.0859 + 0.0010 = 0.0869 | 0.0908 |

Do it once on paper. After that a PID has no secrets. Look at the last line: the error is nearly zero and $u$ is not, so $y$ will go above 1. An integral has to give back what it has collected, and only an error of the other sign can take it away.

**Where does $h$ come from?** Many blocks want you to type the period. Then somebody changes the task from 100 to 200 ms, forgets the block, and the integral runs at half speed. This block measures the time between its calls itself.

## 4. How slow may the task be?

Take a loop that is well behaved on paper: a process $y' = u$ with $K$ = 2 per second and $T_i$ = 2 s. Two equal poles at $-1$, the error is $(1 - t)e^{-t}$. Now the controller looks every $h$ seconds. The loop becomes

$$z^2 + \left(hK + \frac{h^2K}{T_i} - 2\right)z + (1 - hK) = 0$$

and it is stable only while both roots are inside the unit circle, here for $h < \sqrt{8} - 2 = 0.83$ s. At 0.8 s the loop trembles for a long time and comes to rest. At 0.85 s it swings more and more, with the **same** $K$ and $T_i$. Nothing in the program is wrong. It only looks too seldom.

So a period belongs to the tuning. Who changes one has to check the other. A usual wish is that the task runs many times within the time in which the loop reacts.

## 5. Windup

In the study "A small and a large step of the setpoint" the level shall go from 1.1 to 2.0 m. P alone asks for 500 · 0.9 = 450 % of valve. The valve gives 100 %, and for more than a minute it can do no more.

A simple integral does not know that. It sees an error and adds and adds. When the level arrives, I stands at some absurd value, and the valve stays open far above the setpoint until the error of the other sign has taken all of it away. This is **windup**. Operators know it as "the controller is asleep".

The cure: compare what you wanted, $v$, with what got out, $u$, and take the difference from the integral.

$$I \mathrel{+}= \frac{h}{T_t}(u - v)$$

Run the study and look at `Valve_One`: it leaves 100 % at 275.6 s, two seconds **before** the level has reached 2.0 m, and the level goes to 2.08 m. Then add `Tt := T#24h` to the call in `OneLoop`, which switches the cure off in practice, and run again: the valve stays open until 319 s, and the level goes to 2.56 m.

## 6. By hand, and back

In manual a person moves the valve. Meanwhile the integral would run to somewhere. On the way back to automatic the valve would jump there: a **bump**. So in manual the block calculates backwards. It asks: with which I would my sum be what the person set?

$$I = u - P - D$$

Then automatic goes on from exactly this place. In the study "By hand, and without a measurement" the valve is put to 60 % at 120 s and given back at 140 s. Look at the signal: no jump back to where it was. It starts at 60 % and then moves, because the level has become too high meanwhile.

The same idea is used for new settings. When $K$ changes, P jumps, so I takes the opposite jump, and the output stands still.

## 7. When the measurement is gone

A PID with a dead transmitter is dangerous, because it is busy. It sees an error that never changes and opens the valve to the end. Here `PvOk` comes from the quality of the channel (`docs/learning/analog-signals-and-quality.md`). While it is FALSE, the output waits at its last value.

Is waiting right? For half a minute, often. For an hour, in a tank that overflows, no. That is a decision for your plant: an alarm, a time, a position by hand.

## 8. Two controllers for one valve

Run "The supply pressure drops". The pressure falls to 70 %, so the same valve position gives less water. With one loop nobody notices until the level has fallen; the error is small, but it lasts for two minutes.

The cascade has a second PID for the flow. The level controller does not say "valve to 57 %". It says "I want 4 l/s", and the flow controller looks after it, and sees in a second that the flow is too small. The level falls by about 2 mm instead of 25 mm.

Conditions: the inner loop must be clearly faster than the outer one, and it needs a measurement of its own. And a new trap: when the inner valve is at its end, the outer integral winds up, although the outer output is inside its limits. So the outer controller must be told (`Track`), as in the example.

**Ratio** is the small sister: one flow follows another. `RATIO` multiplies, and its output is the setpoint of a PID.

## 9. Why nobody can give you safe values

$K$ = 500 % per metre in the example is not a good value. It is **this** tank's value. It comes from a calculation: 1 % of valve changes this level by 0.0002 m/s; I wanted two equal poles at $-1/20$ per second; so $K = \dfrac{2/20}{0.0002} = 500$ and $T_i = 2 \cdot 20 = 40$ s. Your tank has another area, your valve is not linear, your transmitter is slow, and your pump must not start too often.

The library therefore starts with $K$ = 0. It does nothing until you have decided.

And a simulation shows the loop that you described, not the plant that you have.

## Try it

1. Change the period of the task to 5 s, then to 8 and 10 s. When does `Valve_One` begin to swing, although nothing else has changed?
2. Set `B := 0.0` in `LevelPID`. What happens to the setpoint step, and what to the pressure drop?
3. In the cascade change `High` of `LevelPID` from 10 to 30 l/s, more than the valve can give, and run the large step. Then delete `Track` and `TrackOut` and run again. The highest level goes from 2.08 to 2.31 m. Why?
4. Set a breakpoint in the unit `PID` at the line of the back-calculation and walk through the scan in which the valve reaches 100 %.

Sources: Åström and Hägglund, *PID Controllers*, 2nd ed. 1995, pp. 64, 73 to 77, 83 to 85, 95 to 108, 278 to 279; Seborg and others, *Process Dynamics and Control*, 4th ed. 2017, section 15.2. Details and equations: `docs/specs/control-library-1.0.md`.
