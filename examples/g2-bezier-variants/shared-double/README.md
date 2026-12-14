# Share a double-precision velocity difference

Replace the three expanded coefficient expressions with:

```cpp
const double dv = double(v_1) - double(v_0);
const float A =   6.0 * dv;
const float B = -15.0 * dv;
const float C =  10.0 * dv;
```

Keep all other initialization expressions, including unsuffixed literals,
unchanged. This tests algebraic simplification separately from FP precision.

From this directory, run `../run-one.sh m3 shared-double` or
`../run-one.sh m7 shared-double`. Each output directory contains the generated
kernel and `variant.patch`, which records the exact source change.
