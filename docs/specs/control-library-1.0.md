# Control library quantic-control, version 1.0.0

Status: built with WP-5.41. Two function blocks, `PID` and `RATIO`, and the enumeration `PID_Form`. Explained from the beginning: `docs/learning/pid-in-a-controller.md`.

**This library gives no tuning.** The gain is 0 until you enter one. Nothing here says that a setting is safe for a plant. It is a simulation: no conformance with IEC 61131-3 and no
equality with a product's PID is claimed.

Sources: [AH] Åström and Hägglund, *PID Controllers: Theory, Design, and Tuning*, 2nd ed. 1995. [S] Seborg, Edgar, Mellichamp and Doyle, *Process Dynamics and Control*, 4th ed. 2017.
Both in `docs/sources/entries/control-library-books-2027-01-01.yaml`. What is marked **(choice)** is a decision of this project.

## 1. How the library reaches a program

The blocks are Structured Text, not hidden code. Adding one puts a copy of its unit into the project (page Programs, "Add from the library"; API `GET /automation/library`). So

- everybody can read the statements, and the debugger goes inside them;
- a project keeps its copy. A later version of the library changes nothing in it;
- the block needs the language profile `quantic-st-1.0` and no change of it.

The ID of a unit holds the version. When a copy was changed and still has the name of the library, the check says so (`LIBRARY_CHANGED`, a warning). Under a name of its own it is yours and is not compared.

## 2. PID

Call it once in each run of a cyclic task. Times are TIME, all numbers of the calculation LREAL, `Out` and `Error` REAL.

### Equations

Standard form with setpoint weight $b$ and a filtered derivative of the measured value [AH equations 3.9, 3.20 and 3.22, pp. 64, 73 and 76], with $e = r - y$ and $K_c = K$, or $-K$ with `Direct`:

$$v = \underbrace{K_c\,(b\,r - y)}_{P} + \underbrace{\frac{K_c}{T_i}\int e\,dt}_{I} + D, \qquad \frac{T_d}{N}\frac{dD}{dt} + D = -K_c T_d \frac{dy}{dt}, \qquad u = \min(\max(v, \text{Low}), \text{High})$$

One step, with $h$ = time since the last call [AH equations 3.26 to 3.35 and Table 3.1, pp. 95 to 99]:

| `Method` | $I_k - I_{k-1}$ | $D_k$ |
| --- | --- | --- |
| `Backward` (start value) | $\dfrac{K_c h}{T_i} e_k$ | $\dfrac{T_d D_{k-1} - K_c T_d N (y_k - y_{k-1})}{T_d + N h}$ |
| `Tustin` | $\dfrac{K_c h}{T_i}\cdot\dfrac{e_k + e_{k-1}}{2}$ | $\dfrac{(2T_d - N h) D_{k-1} - 2 K_c T_d N (y_k - y_{k-1})}{2 T_d + N h}$ |
| `Forward` | $\dfrac{K_c h}{T_i} e_{k-1}$ | $\left(1 - \dfrac{N h}{T_d}\right) D_{k-1} - K_c N (y_k - y_{k-1})$ |

Backward is well behaved for every setting. Tustin lets D change its sign from step to step when $N h > 2 T_d$. Forward is not stable then, so the block refuses it.

### Inputs

| Name | Start | Meaning |
| --- | --- | --- |
| `SP`, `PV` | 0 | setpoint $r$ and measured value $y$, in one unit |
| `PvOk` | TRUE | TRUE while `PV` is good. Connect the quality tag of the channel |
| `K` | 0 | gain, 0 or more, output units for each unit of the error |
| `Ti`, `Td` | 0 ms | integral and derivative time. 0 switches the part off |
| `B` | 1 | setpoint weight $b$ in the proportional part |
| `N` | 10 | the derivative gives at most $K N$. Common values are 8 to 20 [AH p. 77]; 10 is a choice |
| `Low`, `High` | 0, 0 | limits of the output. They must be given |
| `Bias` | 0 | output at no error without an integral, and the value from which an integral starts |
| `Direct` | FALSE | FALSE: the output rises when `PV` is too low, as for heating. TRUE: it rises when `PV` is too high, as for a pump that empties a tank |
| `Manual`, `ManualOut` | FALSE, 0 | a person gives the output, inside the limits |
| `Track`, `TrackOut` | FALSE, 0 | something after this block decides what gets out, and `TrackOut` says what it is |
| `Tt` | 0 ms | tracking time. 0 means $\sqrt{T_i T_d}$ [AH p. 85], or $T_i$ without a derivative (choice) |
| `Method` | Backward | the discrete form |

### Outputs

`Out`; its parts `P`, `I`, `D` before the limits; `Error`; `AtLow`, `AtHigh`; `Held` (bad measured value); `BadSettings`; `Cycle`, the time since the last call as the block measured it.

### Rules

1. **Time.** The block measures $h$ with a timer of its own. Uneven calls, skipped runs and another period need no change. More than one hour counts as one hour (choice). A second call in the same scan
   sees $h = 0$ and adds nothing.
2. **First call**, also after a restart: $D = 0$, no step of the integral, and $I$ so that the output starts at $K_c e$ + `Bias`. With $b = 1$ that is $I$ = `Bias` (choice).
3. **Limits.** What did not get out is taken from the integral at the next call: $I \mathrel{+}= \min(1, h/T_t)\,(u - v)$ [AH pp. 83 to 85, 108; the limit of 1 is a choice]. With a standing error at a limit $v$
   settles at $u + K_c \dfrac{T_t}{T_i} e$ [AH p. 84]. With `Track` the value `TrackOut` stands in the place of $u$.
4. **Manual.** `Out` is `ManualOut` inside the limits. The integral is set in each call so that $P + I + D$ = `Out`, so automatic goes on from there. [AH pp. 103 to 105] lets it track with $T_t$; here it is immediate (choice).
   A controller without an integral has nothing to adjust, so it jumps to $P$ + `Bias`.
5. **New settings.** $P + I$ stays what it was for the old signals [AH equation 3.41, p. 106]. Switching the integral off is the exception: the output goes to $P$ + `Bias`.
6. **Bad measured value** (`PvOk` FALSE): the output waits, and nothing integrates. `Manual` still works. At the first good value the integral is set so that the output goes on from where it is,
   without a derivative out of the gap (choice). Whether to wait is right for your plant is your decision: use `Manual` with a value of your own if it is not.
7. **Settings that make no sense** give `BadSettings`, and the output waits: a negative `K` or time, `Low` not below `High`, `N` not above 0 with a derivative, `Forward` with $N h \ge 2 T_d$. After the repair it goes on without a bump.

## 3. RATIO

The setpoint of one flow follows another, *wild*, flow: `Out` = `Factor` × `Wild` + `Offset`, between `Low` and `High`. `Out` is the setpoint of the controller of the second flow [S section 15.2, method II, p. 265].
With `WildOk` FALSE the output waits. `Low` not below `High` gives `BadSettings`.

## 4. Cascade

Two PID blocks: `Out` of the outer one is `SP` of the inner one. Run the inner one at least as often. The outer one must know when the inner one does not follow [AH pp. 278 to 279]:

| Inner controller | Outer controller |
| --- | --- |
| at a limit | `Track := Inner.AtLow OR Inner.AtHigh, TrackOut := ` measured value of the inner loop |
| in manual, or with a setpoint of its own | `Manual := TRUE, ManualOut := ` measured value, or the setpoint, of the inner loop |

The example `examples/automation/plc_control` does both.

## 5. Evidence

`packages/py/qe_plc/tests/test_control_library.py`: all three forms against the polynomial difference equation of [AH] equations 3.38 to 3.40, written separately, with random signals and settings; steps worked by hand on an integrating
process; the closed solution of the continuous loop; the period from which the sampled loop is not stable; limits, modes, settings, bad values, uneven times, restart.

Not in the library: automatic tuning, gain scheduling, split range, override selectors, ramps for a setpoint, an output for motor-driven valves. No product was measured.
