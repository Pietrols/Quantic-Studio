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
