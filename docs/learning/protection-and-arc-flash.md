# Protection coordination and arc flash

Built in `qe_power.native.protection`.

# Part 1: grading

## The rule

The device nearest to the fault must trip first. The one behind it waits, long enough to be sure the first has failed.

    IEC curves             t = TMS k / ((I / Is)^p - 1)
    North American curves  t = TD / 7 (A / ((I / Is)^p - 1) + B)

I is the current through the device and Is its setting. A long wait is safe for grading but bad for the arc, as part 2 shows.

## Example by hand

Standard inverse (k = 0.14, p = 0.02), TMS = 0.1, setting 400 A, fault current 4000 A:

    t = 0.1 x 0.14 / (10^0.02 - 1) = 0.297 s

## Margin

Margin = relay time of the backup - relay time of the primary. It covers the breaker opening, overshoot, errors of relays
and current transformers, and a reserve.

One fault current is not enough. Two curves can grade at 10 kA and cross at 2 kA. We search all fault levels up to the
calculated one and report the smallest margin.

How to search matters. Our first version tried 400 currents, 1.7 % apart. A review of the code found the hole: a backup
set at 1002 A and a primary at 1015 A. Between them only the backup trips, and no trial current landed there, so the pair
was called graded. More samples only make the hole smaller.

The better question is where something can change at all. A device starts at its setting and jumps at its instantaneous
setting, nowhere else. Those currents cut the range into at most five regions. Whether a device operates is the same
everywhere inside a region, so one look per region decides it, however narrow it is. Inside a region both curves are
smooth, and there a numerical minimum is safe.

The lesson is general: sample smooth functions, but calculate where they jump.

## Each device sees its own current

Two parallel feeders share a fault, so each relay sees half. A transformer changes the current by its ratio. Motors feed
in from the other side. The study calculates the current at the place of every device. In the example plant a feeder relay
set at 600 A never sees a fault behind the 0.4 kV transformer: only 560 A flow through it.

## Which relay trips first, second and third

Grading compares two curves at one current. A real fault is a story in time: a relay trips, its breaker opens, the current finds another
way, and the relays that are left see something new. The study tells that story (`operation.py`):

    1. solve the network for the fault, with the breakers that are open now
    2. every relay adds  dt / t(I)  to its share. t(I) is its curve at the current it sees now
    3. go to the next event: a share reaches 1, or a breaker has finished opening
    4. an open breaker moves its end of the element to a place of its own. Back to 1, until nothing flows into the fault

Why a share and not one time? An old disc relay turns faster when the current rises. If it has done 60 % of its way at 2 kA and the current
doubles, it needs 40 % of the shorter time. A digital relay copies this.

    share at time T = integral of dt / t(I(t)), and the relay trips when it is 1

A fault along a line is easy: the line becomes two lines, of x and 100 - x percent, with a new terminal between them.

**Nearest relays.** From the fault we walk along every way to a source. The first relay on each way must open, and nothing else. If another
one opens as well, healthy plant goes dark: not selective. Either end of the same line or transformer is right, because both switch off the same element. If nothing stands on one of the ways, the fault goes on: not cleared.

**Second and third.** We let all relays that tripped fail, and run the story again. Then once more.

What the examples teach:

- Two relays 0.05 s apart are not graded, even if the right one is first. While its breaker opens (0.06 s) the current still flows, and the
  second relay trips too.
- An earth fault behind neutral resistors draws 600 A. Phase elements at 1000 A never see it. The earth element measures 3 I0, which is
  nearly zero without a fault, so it can be set at 20 A.
- A cable fed from both ends needs a relay for both ways. When the first end has opened, the other end carries the whole fault.
- Two parallel feeders: the relay at the far end of the healthy one sees the same current as the one at the faulty one. No setting can tell
  them apart. Only a relay that knows the direction can. That is the reason for directional relays.

Left out, and said in every result: load current, errors of current transformers, motors as a source (their current is gone after a few
periods, but an instantaneous element can still see it), and slow reset.

| Check | Reference |
| --- | --- |
| currents in every element, four fault types, at every busbar | the short-circuit engine |
| current at a place along a line | hand calculation |
| sum of the currents at every healthy busbar, per sequence | zero, Kirchhoff |
| first, second and third time of a radial feeder | the curve formula by hand |
| times in a ring, where every opening changes the currents | an integration in steps of 1 ms |

# Part 2: arc flash

## The idea

An arc in open switchgear heats the person in front of it. The energy per area is

    E proportional to arcing current x time / distance^x

You choose none of the current, some of the distance and most of the time. Time is what the protection settings decide.

## The steps

    1. bolted fault current from the network
    2. arcing current, always smaller: the arc has a voltage drop. At 0.4 kV it is about half
    3. time of the clearing device at that smaller current, plus the breaker
    4. the same with 85 % of the arcing current. Less heat per second, but the relay may take much longer
    5. the larger energy counts

If the device never trips at one of the two currents, no energy is given and the check fails.

## Read this before you use a number

The equations are those of IEEE 1584 from 2002. The standard was completely revised in 2018. Its coefficients are in a
standard we do not own. The results are good for comparing options: faster relay, larger distance. They must not be used to
choose protective clothing or to print a label.

Lee's method covers voltages above 15 kV and gaps outside the tested range. It gives far higher values.

## Two rules about the clearing time

- A relay needs at least one cycle, also when its instantaneous element picks up. We add that to the opening time of the
  breaker.
- An arc burns until the last source is gone. If the chosen device carries less than 95 % of the fault current, another
  source keeps feeding the arc. The study then says so and names the share. Choose the device that opens last.

## How we know it is right

| Check | Reference |
| --- | --- |
| eight curves at ten times the setting | calculator |
| current through every element next to a fault | the fault engine |
| arc at 11 kV and at 0.4 kV | hand calculation |
| ten busbars from 0.4 to 33 kV, solved by a commercial program with the 2002 equations and Lee's (private study notes) | arcing current and boundary equal in all printed digits, energy within 0.05 % |
| two worked textbook examples, private | within 0.4 %, the rounding of the book |

One remark on those examples: for an arc in open air the book's calculation uses the exponent for switchgear, while its
table gives 2. We use the table.
