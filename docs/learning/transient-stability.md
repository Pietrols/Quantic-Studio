# Transient stability

Built in `qe_power.native.dynamics`. Read `three-phase-short-circuit.md` first.

## The question

A fault close to a power station stops the electrical power, but the turbine keeps pushing. The rotor speeds up. If the
fault lasts too long, the rotor runs away from the grid and the machine falls out of step. How long is too long?

## The equations

    d(angle)/dt = w0 dw
    2 H d(dw)/dt = Pm - Pe - D dw

H is the stored energy over the rated power, in seconds. H = 4 s means that at full power the rotor could feed the network
for 4 s before it stands still.

Classical model: the machine is a constant voltage E' behind its transient reactance. Loads are admittances. The network then
reduces to one small matrix between the machines, one for each state: before, during and after the fault.

    Pe = Re(E conj(Y E))

## By hand: the equal-area criterion

One machine of 100 MVA, H = 4 s, xd' = 0.3, feeds 80 MW through 0.2 pu into a stiff grid at 1 pu. Its terminals are at 1.02
pu. A solid fault at the terminals clears by itself.

    E' = 1.094 pu at 21.4 deg            P = 2.19 sin(angle)
    last angle with P = 0.8 on the falling side: 158.6 deg

During the fault Pe = 0, so the rotor gains energy evenly. Afterwards it must lose the same energy before 158.6 deg. Equal
areas give the largest clearing angle, 93.2 deg, and with constant acceleration

    t = sqrt(4 H (93.2 - 21.4 deg in rad) / (w0 Pm)) = 0.282 s

The engine finds the same time by trying: it halves the interval between a stable and an unstable fault until 0.1 ms is left.

## Reading the result

Protection and breaker must clear well inside the critical time. Two things help: a faster breaker, and a stronger connection
that remains after the faulted line has opened.

## After the first swing: rotor circuits and controls

The classical model has no damping of its own and knows one second. What happens afterwards depends on the windings of the
rotor and on two controllers. Give a machine **rotor circuits** and the study follows them.

### Where the reactances come from

In each axis the machine is a mutual reactance with rotor windings behind it, all in parallel seen from the stator:

    Xd   = Xl + Xad
    Xd'  = Xl + 1 / (1/Xad + 1/Xfd)
    Xd'' = Xl + 1 / (1/Xad + 1/Xfd + 1/X1d)

Right after the fault every winding holds its flux, so the reactance is Xd''. The damper gives up first (T''), the field later
(T'), and at last only Xd is left. The engine turns the data sheet back into Xfd, Rfd, X1d, R1d and follows the flux:

    d(flux)/dt = w0 (voltage - R i)

A turbine generator has a solid rotor that works as a second winding in the q axis: give Xq' and Tq0'. A hydro generator has
salient poles: leave them empty.

Saturation: iron needs extra field current. S(1.0) = 0.1 means 10 % more than the air-gap line at rated voltage.

### Voltage regulator: helps first, hurts later

A regulator sees the voltage fall and pushes the field to its ceiling. That adds electrical power and brakes the rotor in the
first swing. But a fast regulator with a high gain reacts to every later swing too, a little late, and that takes damping away.
Try it on `stability-with-controls.json`: raise the gain and watch the table of oscillations.

A **power system stabiliser** adds a signal from the speed, shifted forward in time, so that the field pushes at the right moment.

### Governor: slow, and with water even backwards

Droop 0.05 means: 5 % more speed closes the gate completely. In a hydro plant the water in the pipe has inertia. Close the gate and
the power first rises, because the water keeps coming through a smaller hole:

    turbine = (1 - s Tw) / (1 + s Tw / 2)

A governor that is quick enough for steam would swing. So hydro governors have a temporary droop that is much larger than the
permanent one and fades out with the reset time.

### Oscillations of the undisturbed plant

Without any fault: if you push the plant a little, does it come to rest? The study linearises all equations and lists the
eigenvalues s = growth + j 2 pi f. Damping ratio = -growth / |s|. A machine against a grid swings at 1 to 2 Hz. Below 3 to 5 %
damping, operators worry.

## When the simulation itself fails

"Stable" means: the simulation reached its end and no machine fell out of step. If the integrator gives up half way, nobody
knows what comes after. So the study then has no result at all, and says at which moment and in which phase it stopped. The search
for the critical time does the same, because one failed trial would move the answer.

An integrator can also get stuck without failing. After a regulator hits its limit the slope of the field voltage jumps. LSODA then
takes tiny steps to pass the jump, and with a voltage transducer of 1 or 2 ms it can keep them: steps of a billionth of a second, for
ever. The study therefore looks at the pace every 2000 slopes. With `n` slopes spent on a time `dt` of a phase of length `T`, the whole
phase needs about

$$N = n \frac{T}{dt}$$

slopes. When `N` is above what one study may cost, the phase starts again with Radau, an implicit method that carries no memory of
earlier steps. Checked against DOP853 at a tolerance a thousand times finer, the angles agree to six digits. If the whole study still
costs too much, it stops and says how far it came.

## What it does not do

| Missing | Why |
| --- | --- |
| Faults with earth or between two phases | the negative and zero sequence would need their own networks during the fault |
| Motors as machines | they are impedances here; `dynamic-motor-starting.md` runs one motor up |
| Manufacturer models of exciters and governors | one general form of each. Fit its values to the test curves of your machine |
| Rotating exciters with their own saturation | the exciter is one time constant with firm limits |
| Out-of-step, undervoltage and excitation protection | only the opening you enter acts |

## How we know it is right

| Check | Reference |
| --- | --- |
| Critical time, classical | equal-area criterion, and a separate simulation of the whole network |
| Rotor circuits without change of flux | the classical model, same curve |
| Field, regulator, steam and hydro governor through a fault with the ceiling reached | the same plant written in the test with other state variables, angle within 0.02 deg |
| Transfer functions of all controls | block diagrams, from 0.05 to 20 rad/s |
| Six fault cases of a textbook with manual field, regulator and stabiliser (private) | same outcome in all six, and the same swing in which it is lost |
| 14 sets of eigenvalues of the same book, from the field alone to dampers, regulator and stabiliser (private) | every printed digit in 13 sets; in the set with the highest stabiliser gain five values are one unit off, when small changes of saturation are treated as the book does |

On the last point: the book keeps the two axes apart when saturation changes a little. We follow the real saturation curve, where one
axis also changes the other. That moves the swing of that example from 6.41 to 6.33 rad/s, 1 %.

## Try it

    uv run qe power plant examples/power_station_v1/network.json --study-command examples/power_station_v1/transient-stability.json --out out
    uv run qe power plant examples/power_station_v1/network.json --study-command examples/power_station_v1/stability-with-controls.json --out out

Raise H of G1 to 8 s. By which factor should the critical time grow if G1 stood alone?
