# Analog channels in a study (WP-5.14)

The document is CC-25, `docs/contracts/automation-v1.md`. This page says what a run does with it. Explained with examples:
`docs/learning/analog-signals-and-quality.md`.

A channel **takes part** when it is `analog`, has a tag and has at least one of the parts `scaling`, `limits`, `filter_ms`, `deadband`, `stale_after_ms`,
`quality_tag_id`. Any other channel only connects a wire with a tag and changes nothing. So a project without these parts gives the same results as before.

## Input

Each time a channel is read, these steps follow in this order. The first two can end the list with a bad value.

| Step | What | Quality when it fails |
| --- | --- | --- |
| 1 | has any value arrived since the controller was switched on? | `NO_VALUE` |
| 2 | did new values stop `stale_after_ms` ago, or longer? | `STALE` |
| 3 | is the raw value below `under` or above `over`? A value equal to a limit is good | `UNDER`, `OVER` |
| 4 | the straight line: $y = y_0 + (x - x_0)\dfrac{y_1 - y_0}{x_1 - x_0}$ with $(x_0, y_0)$ = (`raw_low`, `low`) and $(x_1, y_1)$ = (`raw_high`, `high`) | |
| 5 | does the value fit the type of the tag? | `RANGE` |
| 6 | the filter | |
| 7 | the deadband: a value goes on when it differs from the last one by `deadband` or more | |

The line goes on beyond its two points. Nothing is clamped, because a clamped value hides that something is wrong. Nothing has a default: a missing part is not checked.

**Filter.** A first order element with the time constant $\tau$ = `filter_ms`. Between two events its input $x$ is constant, so the exact solution is used and no step size exists:

$$y(t) = x + (y_0 - x)\,e^{-(t - t_0)/\tau}$$

The result does not depend on the scan period, and not on how often anybody looks. The first good value, and the first one after a bad value or a stale time, passes at once: the filter starts there.

**Bad value.** The tag gets what `answer` says: the `last` value that it was given, the `low` or `high` end of the scaling, or `value`. This holds for every reason except `NO_VALUE`; then the tag keeps
its start value. A channel without `limits` keeps the last value. The quality tag is TRUE only for `GOOD`. After a bad value the first good one passes whatever the deadband is.

**When.** In a study of one task the channels are read at the start of each scan, together with the other inputs. In a study of a CPU they are read when any task starts, and each task works on the copy that it took
at its own start. Changes of a quality tag can start an event task.

**Off and on.** While a controller is off nothing arrives, but the world goes on. After a restart the channel has forgotten its filter and its last value, and the raw value of that moment arrives.

## Output

An output may have a scaling only. The raw value is the same line turned round, $x = x_0 + (y - y_0)\dfrac{x_1 - x_0}{y_1 - y_0}$, each time programs give their outputs.
When it leaves the two points the run says so once (`CHANNEL_OUTSIDE`). Real cards stop at an end of their own, and this study does not know where.

## Events

The target is the ID of the channel.

| `port` | `value` | Meaning |
| --- | --- | --- |
| none | number | a new raw value |
| `value` | number | a value in engineering units. It is turned into the raw value of the line. Needs a scaling |
| `updates` | true or false | new values arrive, or not. While it is false the raw value outside can change and the controller does not see it. At true the raw value of that moment arrives |

Without an event no value ever arrives, and the quality is `NO_VALUE`. While new values arrive, a value that does not change is not stale.

## Result

- Signals `<channel> raw` and `<channel> quality`. The raw signal shows what is outside, also while it does not arrive. Two channels with one name get the name of their card in front.
- `channels`: for each one its tag, unit and settings, the last raw value and value; for an input also the quality at the end, how long it was bad in all (`bad_ms`), since when (`first_bad_ms`), for which reasons, and when a value last arrived (`updated_ms`).
- The settings and events of the channels belong to the input hash. A name does not.

A study of **one program alone** sets its tags itself, as before. Channels take no part, and the run says so for each one that the program uses (`CHANNEL_NOT_USED`).

## Refused by name

| Code | When |
| --- | --- |
| `CHANNEL_CONFLICT` | a program or a motor starter also gives the tag of an input channel its value |
| `EVENT_TARGET` | an event on a tag that a channel gives its value, a port that a channel does not have, or `value` without a scaling |
| `EVENT_VALUE` | the value is no number, is not finite as a raw value, or does not fit the tag of a channel without scaling |

## What is simplified

- A raw value is an exact number. Resolution, noise, conversion time, temperature and the accuracy of a card are not in it. To see the resolution of a card, give rounded raw values.
- All channels of a controller are read in the same instant. Real cards convert one channel after another, and a remote card adds the time of its network.
- What happens to an output when the controller stops is not modelled. It stays at its last raw value.
- No product's status word and no product's thresholds are copied. Names and reasons are our own.

## Sources

Straight line and first-order element: Bentley, *Principles of Measurement Systems*, 4th ed. 2005, equation 2.1, pp. 9 to 10, and equation 4.5, p. 52 (`docs/sources/entries/bentley-2005-measurement-systems.yaml`).
The order of the steps, the restart of the filter after a bad value and the names of the reasons are choices of this project.
