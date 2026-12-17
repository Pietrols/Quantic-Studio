# Benchmarking
A numerical solver must not generate its own expected result. Independently
derived cases and a different solver implementation provide different failure
detection. Absolute error is |actual - reference|, with angles compared modulo
360 degrees. A tolerance is a declared acceptance threshold, not a value to
increase until a test passes. Runtime observations depend on workload, machine,
versions and thread settings; preserve raw repeats rather than quoting one time.
