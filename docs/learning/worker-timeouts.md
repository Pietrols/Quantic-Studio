# A test must not race the machine

## The idea

A study runs in a process of its own. If it takes too long, the runner kills it and gives its place back, so that the next study can start.
The test for that has two halves:

    1. a job that sleeps 5 s, with a limit of 0.05 s        must end in STUDY_TIMEOUT, twice
    2. a job that answers at once, in the same place          must succeed, which proves that the place was given back

Both halves used the limit of 0.05 s. The first half wants a short limit. The second half does not: starting Python alone takes about 0.02 to
0.05 s, and longer when other programs use the processor. So the test measured the load of the machine, and a good commit turned red.

## The rule

A time limit in a test may only decide the outcome that it is there to decide.

    must fail in time       short limit, and a job that is much longer        0.05 s against 5 s, a factor of 100
    must succeed            generous limit, far above the time it needs       60 s against 0.05 s

With both, the test gives the same answer on a slow and on a fast machine. A generous limit costs nothing, because a job that succeeds ends
long before it.

## How we know it is right

20 runs in a row passed while every core was busy. With the release of the place taken out of the runner, the test still fails.
