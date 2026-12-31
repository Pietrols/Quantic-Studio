# From the empty sheet to a page you can sign

For Peter. WP-6.09: the first complete piece of Phase 6. Do it once yourself; it takes ten minutes.

## 1. Calculate first

A motor with load (`J = 0.5 kg m^2`, `B = 0.4 N m s`), gain `K = 8`, speed feedback `Kh = 0.2 s`:

```
wn   = sqrt(K / J)                    = sqrt(16)            = 4 rad/s
zeta = (B + K Kh) / (2 sqrt(K J))     = 2.0 / (2 * 2)       = 0.5
overshoot = exp(-pi zeta / sqrt(1 - zeta^2))                = 16.3 %
peak time = pi / (wn sqrt(1 - zeta^2)) = 3.1416 / 3.4641    = 0.907 s
```

Write these four numbers on paper before you touch the computer.

## 2. Draw, run, read

1. New circuit. Parameters `J`, `B`, `K`, `Kh`.
2. Blocks: step, sum with signs `+--`, gain `K`, transfer function `[1]` over `[J B]`, integrator, gain `Kh`, scope.
3. Settings of the run: stop at 5 s. F10.
4. Under Signals enter `1` as the value that `position` goes to. Compare with your paper.

## 3. The record

**Report (PDF)** gives one page. Look at the table "Step response":

```
Overshoot    (peak - end) / (end - first)    (1.16303 - 1) / (1 - 0)    16.303 %
```

It shows the formula, the numbers put in, and the result. Anybody can check it with a calculator, without the program. That is what makes it a **record** and not a screenshot.

At the foot is the **fingerprint** of the inputs. Two reports with the same fingerprint come from the same model. If someone hands you a page with another fingerprint, the model was another one, however similar the curves look.

## 4. Three ways, one engine

```
browser                       ->  qe_api   \
terminal: qe circuit run ...  ->  qe_cli    ->  qe_circuit.project.run_circuit
program                       ->  Python   /
```

All three call the same function, so they cannot disagree. A test compares them row by row anyway. It found something at once: the report listed the fields of a block in another order in the terminal than in the service. No number was wrong, but two equal records must look equal.

```
uv run qe circuit run examples/control_servo --goal position=1 --report-format pdf --out out/servo
```

## 5. What would you sell with this?

A plant that hunts, a speed controller that overshoots, a level that swings: the customer sees "it does not work well". You bring one page before and one page after, with the fingerprint, the settings and the numbers. The second page is the invoice.

## Question

Your report shows 16.303 % and your paper 16.3 %. A colleague gets 18.8 % from a run that stops at 2 s, and did not enter an end value. Who is right?

Answer: you. His run had not come to rest. The program took the last value as the end, and every step reading is measured from there.
