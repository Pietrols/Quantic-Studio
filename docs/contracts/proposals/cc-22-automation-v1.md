# Proposal CC-22: automation model v1

Status: **built with WP-5.01 on 2026-12-30. Peter approved the build that day ("build to 5.07, ask when you need
clarity"). The choices below are Claude's and are listed for his review.**

| Contract | New | Used by |
| --- | --- | --- |
| `automation/project` 1.0.0 | yes | every Phase 5 package |
| `automation/diagram` 1.0.0 | yes | the ladder, block and system editors |
| `automation/capability-profile` 1.0.0 | yes | the program builder and the editors |

The CC-6 files `plc-model`, `plc-scan-request` and `plc-scan-result` do not change. Stored projects stay valid.
(CC-21 is taken by the Phase 4 branch.)

## Choices worth knowing

1. **One project document.** Hardware, tasks, tags and programs are separate lists inside it. A program does not know which
   tag or terminal it uses; a program instance connects them. One program can therefore run twice with different tags.
2. **Every element has an ID, unique in the project.** A rename or a move never changes it.
3. **Declarations are data, statements are text.** This is the CC-6 rule, kept.
4. **Only Structured Text bodies today.** Ladder, function block and sequential chart bodies come as minor versions, each with
   the package that can run them. A contract that stores programs nobody can run would be an empty promise.
5. **A capability profile is named by ID and version.** The program is refused when it needs a type or block the profile lacks.
   `quantic-st-0.1` describes the present engine exactly, including its reset of omitted block inputs.
6. **Units come from the unit library** of `qe_core`, and only integer and real values carry one.
7. **64-bit integers** beyond 9007199254740991 are decimal strings, because a browser rounds larger JSON numbers.
8. **A diagram holds positions only.** It can be lost without changing what a program does.
9. **Two programs writing one tag is a warning,** not an error: it is legal, and the last one to run wins.

## Migration

`migrate_plc_model` makes a new project from a CC-6 model and records the SHA-256 of the source. `to_plc_model` goes back when
nothing newer is used, so the present engine, API and web page can run a migrated project until the integration step. Neither
changes its input.
