# Study cases and operating scenarios

For users who know PowerFactory or ETAP, and for anyone who has kept five copies of one network file.

## The problem

A plant has one set of cables and transformers, but many ways of running: normal, one transformer in
maintenance, night load. Copying the file for each of them fails on the first cable change, because the
change must then be made in every copy.

## Three layers

| Layer | Answers | Example | PowerFactory | ETAP |
| --- | --- | --- | --- | --- |
| Base data | What is built? | F1 is 0.6 km long | network data | base revision |
| Operating scenario | How is it run? | T1 is out of service | operation scenario | configuration and loading category |
| Study case | What do I calculate? | load flow with reactive limits, on grid `plant`, in scenario `T1-out` | study case | study case |

The other products' terms are close relatives, not exact equals.

## The rule

A scenario stores only the differences. For element e and field f:

    value(e, f) = scenario[e][f]   if the scenario has it
                = base[e][f]       otherwise

So a corrected cable length reaches every scenario at once, and a switch opened in `T1-out` stays closed in
the base data. The scenario table in the workbench shows both values and marks where each one comes from.

When a scenario is active, opening a switch or taking an element out of service on the diagram is written to
that scenario. With no active scenario it changes the base data.

## Why results go stale

A result is a function of its inputs: result = f(network, grids, scenario, command). We store the SHA-256
hash of those inputs with the result. If the hash of the present inputs differs, the result describes a
network that no longer exists, and the workbench strikes it through. Undo brings back the old inputs, the
hash agrees again, and the result is current again. No calculation is needed to know that.

## Try it

1. Open the example project, press F10 and read the loading of T2.
2. Choose the scenario `T1-out`. The result becomes stale at once. Press F10.
3. T2 now carries both halves. Results, Compare, puts the two runs side by side.
4. Check by hand: before, T1 and T2 each carry about half of the 14 MW import. After the outage, expect T2
   near twice its loading, a little more because losses grow with the square of the current.
