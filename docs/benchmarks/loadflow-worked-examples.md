# Load flow worked examples

WP-3.19. The tests are in `tests/benchmarks/textbook/test_loadflow_examples.py`. Their data are pages of books, so they live in Peter's
private library and never here. Without `QE_REFERENCES` the tests skip and say so.

    QE_REFERENCES=<private library> uv run pytest tests/benchmarks/textbook

## Results of 30 December 2026

Error means: the largest difference from any printed value, in units of half its last printed digit. Below 1 means every digit
agrees.

| Example | Method | Iterations | Values compared | Largest error |
| --- | --- | --- | --- | --- |
| Grainger 9.5, four buses | Newton-Raphson | 3 | 27 | 0.96 |
| | Gauss-Seidel | 22 | 27 | 0.97 |
| | Fast decoupled XB and BX | 5 | 27 | 0.96 |
| Glover 6.9 to 6.11, five buses | Newton-Raphson | 5 | 24 | 0.90 |
| | Gauss-Seidel | 40 | 24 | 0.90 |
| | Fast decoupled XB and BX | 18 | 24 | 0.90 |

Values are voltages, angles, source powers, and the power at both ends of every line.

Also compared, all in agreement: the first Newton step (Grainger 9.5), the first accelerated Gauss-Seidel sweep of Grainger 9.2 and 9.3
to six decimals, and entries of the admittance matrix (Glover 6.9).

## Where book and program differ

- Grainger prints one angle of the first Newton step with the wrong sign. Its size agrees, and the final angle in the same book
  has our sign.
- One angle of the Glover case is one unit off in the last digit. The program used by the book stops at a mismatch of about 0.1 MVA,
  and this bus is close to its loading limit, where a small mismatch moves the angle most.
- Glover's line powers look like three decimals but step in fours, because the table was scaled from another base. We compare with
  the real step.
- Glover applies the Gauss-Seidel equation twice at each load bus. Our sweep applies it once, as Grainger does, so the first sweep
  of Glover 6.10 is not compared.
