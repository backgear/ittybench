// Feed the same XY endpoints to each firmware's motion adapter.
#pragma once
#include <cmath>
namespace motion_paths {
// Emit endpoints only. The caller starts at (0,0) and drains its own planner.
template<class Go> inline void square(Go go) {
    const float side = 20;
    go(side, 0); go(side, side); go(0, side); go(0, 0);
}
// Six 6 mm straights, each followed by a 3 mm diameter half-circle, then
// a 3 mm straight into the stop. The eight chords per turn are about 0.6 mm.
// Preserve the original g2 fixture's float expressions and operation order.
template<class Go> inline void serpentine(Go go) {
    const float pi = 3.14159265f, radius = 1.5f, chord = 0.6f, straight = 6, last = 3;
    const int rows = 6;
    float x = 0, y = 0;
    int dir = 1;
    for (int r = 0; r < rows; ++r) {
        x += dir * straight;
        go(x, y);
        const float cx = x, cy = y - radius;
        const int n = (int)std::ceil(pi * radius / chord);
        for (int i = 1; i <= n; ++i) {
            const float th = pi / 2 - i * pi / n;
            go(cx + dir * radius * std::cos(th), cy + radius * std::sin(th));
        }
        y -= 2 * radius;
        x = cx;
        dir = -dir;
    }
    go(x + dir * last, y);
}
} // namespace motion_paths
