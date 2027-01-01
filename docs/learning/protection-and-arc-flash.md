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

## Distance protection: measuring how far away the fault is

An overcurrent relay asks "how much?". The answer changes with every source that is switched on or off. A distance relay asks "how far?".
It divides voltage by current. A line has a fixed impedance per kilometre, so the answer is a distance, whatever the source does.

    Z = V / I at the relay        a bolted fault at 60 % of the line gives 60 % of the line impedance

**Six loops.** The relay does not know which phases are in the fault, so it measures all six ways the current can take:

    ab, bc, ca          Z = (Va - Vb) / (Ia - Ib)
    a, b, c to earth    Z = Va / (Ia + k0 3 I0)        k0 = (Z0 - Z1) / (3 Z1)

Why k0? The voltage along phase a is Z1 I1 + Z2 I2 + Z0 I0. With Z2 = Z1 and Ia = I0 + I1 + I2 this is Z1 (Ia + (Z0 - Z1) / Z1 I0), and
I0 is one third of the residual current 3 I0. Leave k0 out and the relay thinks an earth fault is farther away than it is.

**Zones.** Each zone is a circle through the origin of the R-X plane, the mho characteristic:

    |Z - R/2| <= |R|/2        R is the reach, along the angle of the line

| Zone | Usual reach | Usual job |
| --- | --- | --- |
| 1 | 80 to 85 % of the line | trips at once. It stops before the end, as errors must never make it trip for the next line |
| 2 | at least 120 % | covers the rest of the line and waits one grading step |
| 3 | beyond the end of the next line | far backup, waits two steps |
| reverse | a part of zone 1, looking back | backup for the busbar behind the relay |

These rules are in the Alstom guide named below, section 11.6. "Fill from the line" uses 80 and 120 %. The times are yours to choose: the program never
fills them in.

**Which side is the fault on?** Right at the relay the voltage is zero and so is Z, for a fault in front and for one behind. The relay remembers
the voltage from before the fault. If the current lags it by about the line angle, the fault is in front.

For earth faults that is not enough. We tried it on 4000 random networks: in about one of six earth faults behind the relay, a loop of the
*healthy* phases looked like a fault in front, because the residual current also flows through its formula. The negative sequence settles it. Only
the fault makes negative sequence, so it flows from the fault through the relay and out into the network on the other side:

    fault in front    V2 = -Z2 (network behind the relay) I2
    fault behind      V2 = +Z2 (everything in front) I2

Both signs must agree. With this rule none of the 4000 was wrong.

**Infeed.** A second source between the relay and the fault adds current that the relay does not see. The voltage rises, the measured current
does not, and the fault looks farther away:

    Z = Z_line1 + Z_to_fault (1 + I_other / I_relay)

So zone 2 and zone 3 see less far when the other source is strong. Look at the R-X diagram with that source on and off.

What a distance relay fixes: the two parallel feeders above. The relay at the far end of the healthy line sees the fault behind it and stays.

Left out, and said in every result: phase selection, load, errors of transformers and line data, power swings, and the coupling between
parallel lines on the same towers, which can change an earth loop by a lot.

| Check | Reference |
| --- | --- |
| impedance at 0.5, 30, 80 and 99 % of a line, four fault types | x % of the line impedance, in all digits |
| two sources and a fault on the second line | the infeed formula by hand |
| 79, 81, 119, 121 % with zones of 80 and 120 % | the right zone |
| faults in front and behind, 300 random networks in the tests | never the wrong direction |
| three lines in a row | zone 1 of the near relay, then zone 2 or 3 of the one behind it |

Source: Alstom Grid, *Network Protection and Automation Guide* (May 2011), section 11.6 (printed pages 11-4 and 11-5), section 11.9
(page 11-17), and section 9.17.3 (page 9-18) for the direction by negative sequence.

## Directional relays: from which side does the current come?

Current alone has no side. Compare it with a voltage and it does. In front of the relay is a line, which makes the current lag the voltage by
its angle. For a fault behind the relay the current flows the other way, 180 degrees turned.

    phase a     compare Ia with Vbc. Vbc stays healthy when phase a is shorted to earth, and it stands 90 degrees behind Va
    earth       compare I0 with -V0, or I2 with -V2

**The characteristic angle** is the lag at which the relay is most sensitive. It acts 90 degrees to both sides of that. With 45 degrees a phase
element covers everything from 45 degrees leading to 135 degrees lagging. In the guide this is the "90-45 degree connection"; its "90-30" is 60 here.

Why the minus sign for earth? The fault is the only source of I0 and I2. In front of the relay they return through the network *behind* it, so the
relay reads the voltage drop of that network: V0 = -Z0 I0. For a fault behind, they flow through the line and what follows: V0 = +Z0 I0.

**What we found.** Phase elements alone go wrong for earth faults behind the relay. The healthy phases carry a by-product of the
fault current that can look like a fault in front. In 1500 random earth faults it happened in more than half of the cases, with up to 56 % of the
largest phase current. It does harm when the setting is low. So our phase elements also ask the negative sequence, as digital
relays can. An old relay without it can trip where the study says it does not: keep its setting above the healthy phase current.

With a direction, the far relays of two parallel cables look into their own cable only. The healthy one stays in service.

## Differential protection: what flows in must flow out

Measure at every end of a line, a transformer or a busbar and add up:

    difference = | I1 + I2 + ... |         zero, unless there is a fault inside
    bias       = (|I1| + |I2| + ...) / 2     how much flows at all

No time grading is needed, because a fault outside gives no difference. It can trip at once. The price: it protects nothing outside, so
it never replaces the backup.

Why bias? Real current transformers have errors, and errors grow with the current. 5 % of 10 kA is 500 A of false difference. So the relay asks
for more difference when more flows:

    below the corner      difference > slope 1 x bias
    above it              difference > slope 1 x corner + slope 2 x (bias - corner)

**Transformers** need three corrections before the sum means anything:

    size       I x Vn / Vn,hv                        11 kV and 66 kV carry the same power with different currents
    angle      I1 turned by +30 degrees per hour of the clock number, I2 by the same angle the other way
    earth      I0 taken out                           a star winding with earthed neutral has it, the delta has not

A tap changer away from its middle position makes the first correction wrong. At -10 % the zone sees about 10 % difference with no
fault at all. Slope 1 has to be larger than that.

The fault must be *inside* to be seen. A fault at the terminals of a winding lies between the relay and the transformer. In the drawing you
get it by clicking the transformer with the fault tool, near the side you want.

## Thermal limits: is it fast enough for the copper?

For short times all heat stays in the conductor:

    heat = I^2 x t      in kA2 s      and the element carries  ka^2 x seconds

The study adds up the heat step by step while breakers open, also for the case that the first relays fail. That second number is the one that
sizes a cable: it must survive its backup. In the time-current chart the limit is a straight line. Every curve must stay below it.

| Check | Reference |
| --- | --- |
| phase element at eight angles, earth element in front and behind | hand calculation |
| direction, 300 random networks in the tests, 3000 tried | never wrong |
| two parallel feeders, four fault types, three places | only the faulty one trips; without direction both do |
| transformer zone, eight vector groups, four fault types | zero difference for four faults outside, the fault current for faults inside |
| busbar zone with earthing transformers and motors | zero outside, the fault current inside |
| tap changer at -10 % | the ratio by hand |
| heat of a fault that is cleared in two steps | I2t by hand |

Source: the same guide, sections 9.14.2 (printed pages 9-12 and 9-13), 9.17.2 and 9.17.3 (page 9-18), 13.3.3 (page 13-7), 16.19.3.2 (page 16-23) and
17.5.1 (page 17-4).

## Fuses and breakers from a data sheet

A fuse has no formula. Its maker measures it and prints a line on logarithmic paper. You read points from the line, and the program joins them with
straight lines on the same paper:

    share = log(I / I1) / log(I2 / I1)          t = t1 x (t2 / t1)^share

**A fuse has two lines.** At the first the element melts. Then an arc burns, and at the second the current has stopped. A moulded case breaker has a band for
the same reason: no two are equal. Which line counts depends on the question:

    does it act?                       the fast edge
    when is the current gone?          the slow edge
    near device against far device     slow edge of the near one against the fast edge of the far one

A fuse that only *nearly* melts is damaged and will blow for no reason next month. So a far fuse must not even come close to its fast edge.

**The trap between the two lines.** Both lines start somewhere. Take a fuse that melts from 400 A on and whose slow edge starts at 480 A. At 450 A the element
melts, but the maker does not say that the arc goes out. So the program gives no clearing time, writes "not verified", and lets the fault go on until another
device clears it. Never read the first time of the slow edge (130 s, say) as the answer: a missing promise is not a long time.

**What must pass.** A transformer draws several times its rated current for a tenth of a second when it is switched on, a motor for some seconds when it starts.
The device must not act for that. In the chart such a current is a cross. It has to lie to the left of and below every curve of its element.

A size alone does not answer the question for every kind of relay:

    directional element     which way does it flow?                  a load that flows the other way is never seen
    earth element           how much residual current comes along?   a balanced load has none
    differential zone       does it leave at the other side?         an inrush does not: difference = I, bias = I / 2
    distance element        which impedance is that?                 not checked yet

If the command does not say it, the check stays "open", and the study does not report that the limits are met. An open check is no mistake in the scheme and no proof
of it either. It is a question to you.

So every good curve runs through a corridor: above the crosses, below the thermal limit. In the example, 1000 A for 0.1 s blows the fuse with
a melting point of 400 A and 2 s, and passes the one with 600 A and 2 s.

Look at the small currents too. The line of a fuse gets steep there and can cross the thermal limit: a fuse protects against short circuits, not against
overload. For that you need another device, often on the low voltage side.

**When a device fails.** "It survives" is worth little if it only holds as long as every fuse works. So the study also lets the first devices fail, one after the other and
all of them, and takes the worst heat:

    I2t = (current until the first breakers open)^2 x that time + (current after that)^2 x time of the backup

One failure can be worse than two. Two parallel cables feed a fault and one relay fails: the healthy cable opens, and now the other one carries everything. A
small transformer behind large cables is the classic victim. A fault at its low voltage side is load current for the cables, so their relays wait for seconds or for
ever. If the limit has "also if a first device fails", that is a violation. Otherwise the study says it in a message.

Left out: temperature, load before the fault, and the smaller heat that a current-limiting fuse lets through in its first half wave. Maker's data come from you; the
program has none.

| Check | Reference |
| --- | --- |
| time between two points | logarithmic mean by hand |
| a fault current of 399, 401, 479 and 481 A through that fuse | silent; melts; melts; clears |
| inrush of 1400 A, zone with 25 % slope | difference 1400 A against 0.25 x 700 = 175 A: trips, unless the relay has a harmonic restraint |
| heat with the first relay failed, and with one of two ways open | I^2 t by hand from the impedances |
| a formula curve sampled into 150 points | same times and same order of tripping as the formula |
| fuse near and relay far, and the other way round | margins from the right edges, by hand |
| start of a motor at 0.4 kV against a relay at 11 kV | current by the voltage ratio, by hand |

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
