# Recorded demos

WP-3.58. A browser builds a network from an empty project, the way you would: draw, type the data, press F10. While it records, it
compares every voltage on the screen with a reference. A film that exists has therefore passed.

    pnpm --filter qe-web exec playwright test -c playwright.demos.config.ts

Films and caption tracks land in `apps/web/.demos/`: `case9.webm` and `case9.vtt`. The folder is not in git.

| Film | Network | Reference | Where |
| --- | --- | --- | --- |
| case9 | nine buses, public | pandapower | every push: Web workflow, artifact `demo-films`, kept 30 days |
| private-grainger-9-5 | four buses | the printed answers | only on a machine with `QE_REFERENCES` |
| private-glover-6-9 | five buses | the printed answers | only on a machine with `QE_REFERENCES` |

## The private films

They show data of a book, so they stay private: never attach them to a pull request or a release. They need
`fixtures/textbook/` in the private library:

    QE_REFERENCES=<private library> pnpm --filter qe-web exec playwright test -c playwright.demos.config.ts

Then move `apps/web/.demos/private-*` to `demos/` in the private library.

## Speed

`DEMO_SLOW_MS=200` makes every action slower, for a film you want to talk over. The default is 90.

## A new film

Add a network to `apps/web/e2e/demos/prepare.py` and the column and row of each busbar to `PLACES` in `build.demo.ts`. Three
columns and five rows fit on the page.
