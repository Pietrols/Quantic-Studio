# From a terminal run to a service

For Peter. WP-6.04: the engine of batch 1 now runs inside the workbench service.

## 1. Why not just call the engine?

A simulation can take minutes. If the web server calculated it itself, every other click would wait. So the server only **orders** the work:

```
browser  ->  server: "run servo, version abc"
server   ->  starts a worker process, answers at once with a run ID
worker   ->  calculates, writes its waveforms into a folder of its own, reports "40 %"
server   ->  passes the reports on; stores the result when the worker ends
```

A process and not a thread, because a process can be stopped at any moment. Cancel means: the process is ended. Nothing it held can damage the server.

## 2. Two people, one file

You open the project. Meanwhile somebody saves another value. Which one runs when you press the button?

Every saved version has a fingerprint, the **etag**. Your request names the version you see. If it is no longer the newest, the server refuses and says so. The alternative would be a result for numbers you never looked at.

## 3. A file is either whole or not there

The worker writes for minutes. If the power fails, half a file stays. It would look like a short but successful run.

The cure is old and simple: write under a temporary name, and rename at the end. Renaming is one step for the disk. Either it happened or it did not. The result file is written last, so it is the receipt for everything before it.

## 4. Two million values on a screen 1500 points wide

Taking every thousandth value is fast and wrong: a spike of one value would vanish, and the spike is often what you are looking for. The view takes groups of values and keeps the **least and the greatest** of each. The picture is the same as with all values, and a spike stays at any zoom.

**The groups.** The range on the screen holds `n` rows, numbered from 0, and the screen wants `G` groups. Group `g` holds the rows

```
e(g) <= k < e(g + 1)      with  e(g) = floor(g n / G),  g = 0 ... G
```

The groups touch each other, none is empty when `n > 2 G`, and together they hold every row exactly once: `e(0) = 0` and `e(G) = n`. Of each group two rows stay:

```
k_min(g) = the first k in the group with the least    y(k)
k_max(g) = the first k in the group with the greatest y(k)
```

They are drawn in the order of `k`, not "least first". So time never runs backwards, and a rising piece stays a rising piece. At most `2 G` rows remain; with `n <= 2 G` all rows are shown as they are.

**Example.** Twelve rows, three groups, so `e = 0, 4, 8, 12`:

```
k   0  1  2  3 | 4  5  6  7 | 8  9 10 11
y   0  0  1  1 | 1  9  1  1 | 1  0  0  0
```

Group 1 keeps `k = 4` (1) and `k = 5` (9): the spike of one row is there. Every fourth row (`k = 0, 4, 8`) would give 0, 1, 1, and the spike would be gone. The reason is simple: the greatest value of all rows is the greatest value of its own group, so it is always kept:

```
max over g of y(k_max(g)) = max over all k of y(k)
```

**A recording larger than the memory.** The file is stored in chunks. A group may begin in one chunk and end in the next, but that does no harm, because

```
min(A and B together) = min(min(A), min(B))
```

So the service reads one chunk after the other, remembers the best value of each group so far, and forgets the chunk. A recording of 1 GB needs only the memory of one chunk.

But never read a number from that picture. Overshoot and rise time come from the raw values.

## Try it

```
uv run python -m qe_api --project-root examples/power_v1
curl http://127.0.0.1:8765/api/v1/circuits/elements
```

The first line starts the service. The second, in another terminal, lists every element with its fields and limits. The editor of WP-6.07 is built from this list, so a new element of the engine appears there by itself.

## Question

A run was cancelled at 90 %. Why does the service throw away the 90 %, but keep the values of a run that the solver had to give up?

Answer: when the solver gives up, the last values show **why**, and the result says "not valid" with a reason. A cancelled process was stopped anywhere, perhaps in the middle of writing, and you said yourself that you do not want it.
