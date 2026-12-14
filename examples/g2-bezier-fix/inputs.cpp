#include "fixture.h"
volatile Input inputs[4][16];
void prepare_inputs() {
    const unsigned counts[] = {2, 3, 4, 8, 16, 32, 64, 128};
    uint32_t rng = 0x514e7a93;
    for (unsigned i = 0; i < 16; ++i) {
        rng = rng * 1664525u + 1013904223u;
        const float base = 1.0f + float(rng % 100000u) / 100.0f;
        const float delta = 0.1f + float((rng >> 12) % 100000u) / 10.0f;
        const float n = float(counts[i % 8]);
        inputs[0][i].v0 = base;
        inputs[0][i].v1 = base + delta;
        inputs[1][i].v0 = base + delta;
        inputs[1][i].v1 = base;
        inputs[2][i].v0 = base;
        inputs[2][i].v1 = base;
        inputs[3][i].v0 = base;
        inputs[3][i].v1 = base + 0.001f;
        for (unsigned s = 0; s < 4; ++s) inputs[s][i].segments = n;
    }
}
