# Structured Text editor and debugger (WP-5.09)

The debugger walks through a study of `automation.json` statement by statement. It shows the same run as the study, slower. It gives no
result, stores nothing in the project and needs no saved project. Code: `qe_plc/debug.py`; screens: `Code.tsx`, `Debugger.tsx`,
`debugger.ts` and `st.ts` in `apps/web/src/power/automation`.

Sources: F1 is `docs/sources/entries/plc-debugging-pages-2026-12-31.yaml`. "(choice)" marks a rule of our own.

## Position

A session stands **between two scans** or **before one statement**. The position is

$$P = (S_k,\; n,\; H_{k-1},\; H_k)$$

with $S_k$ the checkpoint before cycle $k$ ([controller runtime](controller-runtime.md)), $n$ the number of statements begun in cycle $k$ (0
between two scans), and $H$ the overrides of the cycle before and of this cycle. Every answer is calculated from $P$ again. So:

- Nothing runs between two answers. The simulated time stands still for as long as you look.
- The same command from the same position always gives the same answer.
- "Back" is exact. It shows an earlier position again and undoes nothing.
- The service keeps no session, only the prepared runs of the last four questions, to answer faster. The position travels as one packed text (`state`), because a browser would round large whole numbers.

A damaged position, or one of another program, is refused with `DEBUG_POSITION`.

A study of one program alone is walked as a task with this one program. A test compares both with the stored run.

## Commands

| Command | Goes to | Source |
| --- | --- | --- |
| `into` | the next statement, also inside a called function or block | F1 |
| `over` | the next statement at the same level or above; a call is one step | F1 |
| `out` | the next statement after the call. From a program: the next program, or the end of the scan | F1; the second part (choice) |
| `scan` | the end of this scan | F1 ("single cycle") |
| `continue` | the next breakpoint, a fault, or the end of the study | F1 |
| `stay` | nowhere; the same values again, for a new watched name | (choice) |

Every command except `into` also stops at a breakpoint on its way. After the last statement of a scan the session stands between two
scans, so the end of a scan can always be seen (choice).

One statement is one stop. The conditions of an `IF` with its `ELSIF`, and those of a loop, belong to their statement. Schneider's editor
also stops before the condition of a loop (F1); this one stops at the statements inside it.

`continue` answers after 200,000 statements or one second with `status: working`, and the screen asks for the next part. "Pause"
counts between two parts. One scan of more than 20 s is refused with `DEBUG_LIMIT`.

## Breakpoints

A breakpoint belongs to a line of a program unit, so it counts in every instance of the unit. It stops before the first statement that starts
on the line, in every turn of a loop. A line without a statement leads to the next line that has one; the mark is then an open circle. Breakpoints
move with the text. They live in the browser until the project is closed and are not stored (choice).

## Values

- **Open calls** from the program down to the statement, each with its variables. Between two scans: every program with its memory.
- **Beside the lines**: what each statement gave in this scan, the last value for a statement in a loop.
- **Power**, in a ladder program: the elements that let power pass in the last scan, or so far in this one (`power`, a list of [rung, element]). Lines and columns are then rungs and elements ([ladder](plc-ladder.md)).
- **Watch**: a tag, or `Program.Variable` with fields, blocks and indices behind it, such as `Tank_1.Delay.ET` or `Tank_1.Level[3]`.
- **Timeline** of the watched single values since they are watched. The times are those of a study: what comes from outside (a tag that no program writes, an open input, the feedback of a motor starter, and a program input connected to one of them) counts from the start of the scan that reads it, everything else from the end of its scan. A program input that another program writes changes with the values of that program. Of two values at one moment the last one is shown.

In the middle of a scan a tag shows what the last program wrote. The outside sees it only at the end of the scan.

## Overrides ("Hold", in other tools "force")

0. Overrides have to be allowed first ("Allow overrides" on the debug bar). Until then the page offers none. Switching it off releases all.
1. An override acts from the next scan that starts, never inside the scan that has begun (choice).
2. The value is written after the inputs were read and again after the last program (F1). Between these two moments a program can change it, and programs after it see that.
3. It can hold a tag, an open input or output, and the overload relay of a motor starter. A variable inside a program cannot be held (choice).
4. After its release an input shows again what the study gives from outside at that time. A tag that a program writes keeps the value until the next time it is written (choice; the products do not say it).
5. Overrides belong to the session and end with it. They reach no study or project by themselves. The session lists what was held in which scans, and "Keep as a study" makes a copy of the study that
   holds the same signals at the same times ([overrides of a study](controller-overrides.md)). The relay of a motor starter is no tag, so it does not come along; give it an event.
   What the study itself holds is shown with the word "by the study". An override of the session on the same tag comes before it. A banner names every one that acts at the position on the screen, waits for the next scan, or is released or changed and still acts until the next scan. An answer says for each asked override whether it acts (`forces`) and for each tag what holds it (`held`).

## Limits (choice)

200 breakpoints, 100 overrides and 50 watched names in one question; 500 variables of one call and 4,000 values in one answer, then sizes are shown.
200 steps back, and the last 2,000 changes of each watched value in the timeline.

## Editor

Words, comments, texts and numbers have their own form: bold, italic, colour. Colour alone never carries a meaning. A problem is underlined at its place, marked
with an x at its line number and listed below. A text of more than 3,000 lines is shown without marks.

Completion opens while you type a name, after a point, and with Ctrl+Space. It offers variables, fields of structures, outputs of
blocks, inputs inside an open call, functions, conversions, enumeration values and words. What a language has comes from the service
(`symbols` in `GET /automation/profiles`), so an older profile offers less. Enter or Tab takes an offer, Escape closes the list.

| Key | In the text or on the debug bar |
| --- | --- |
| F9 | set or remove a breakpoint on this line |
| F8, F10, Shift+F10 | step into, over, out (F8 and F10 as in F1) |

After a change of the program or the study the session says that it is old, hides its marks in the text and takes no more steps. "Start again" begins with the new text.

## Evidence

| Claim | Test |
| --- | --- |
| Walked by statements, by scans and by `continue`, all example studies give the values of the stored run | `packages/py/qe_plc/tests/test_debug.py` |
| Order of stops, levels, loops, faults, overrides and their release, by hand | same file |
| Damaged positions and wrong questions | same file |
| Text, completion, moving breakpoints, late answers | `apps/web/tests/power/automation/debugger.test.tsx` |
| The whole way in a browser | `apps/web/e2e/automation/automation.spec.ts` |
