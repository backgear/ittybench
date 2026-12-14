# Share a float velocity difference and use float constants

Replace the expanded coefficients with:

```cpp
const float dv = v_1 - v_0;
const float A =   6.0f * dv;
const float B = -15.0f * dv;
const float C =  10.0f * dv;
```

Also suffix all remaining active initialization floating-point literals with
`f`. Do not change global FP semantics or enable fast-math. This intentionally
changes intermediate precision; the velocity/difference fields remain float
in every variant.

From this directory, run `../run-one.sh m3 shared-float` or
`../run-one.sh m7 shared-float`. Each output directory contains the generated
kernel and `variant.patch`, which records the exact source change.
