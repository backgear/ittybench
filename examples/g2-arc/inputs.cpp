#include "fixture.h"
// Defined in a separate translation unit so the kernel compiler never sees the values.
volatile ArcInput arc_inputs[2];
static void set(unsigned i, float r, float lin, float turns, float ct) {
    arc_inputs[i].radius = r; arc_inputs[i].linear = lin; arc_inputs[i].turns = turns; arc_inputs[i].chordal = ct;
}
void prepare_inputs() {
    set(0, 100.0f, 10.0f, 3.0f, 0.0011f);   // helix: r=100, 3 turns, fine chordal tolerance
    set(1, 25.0f, 10.0f, 1.0f, 0.01f);      // single turn, default tolerance
}
