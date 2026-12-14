# Shared motion paths

Give each firmware the same ordered XY endpoints. `motion_paths.h` emits positions in
millimeters through a caller-supplied `go(x, y)` callback. Start at `(0, 0)`; the caller
chooses feed, machine settings, queue service, and when to drain the planner.

- `square`: a 20 mm square, four moves, ending at the origin.
- `serpentine`: six 6 mm straights, each followed by a 3 mm diameter half-circle
  tessellated into eight chords; then a 3 mm straight into the stop. There are 55
  moves, ending at `(3, -18)` mm. This is the rounded serpentine from the g2 planner
  test, not a raster with right-angle connectors.

`examples/g2-planner` and `examples/marlin` use these generators. Each keeps its own
adapter: g2 queues millimeter endpoints through its full line planner; Marlin's
isolated fixture converts them to integer steps and supplies prepared junction
ceilings. Shared geometry does not imply equal motion settings or equal coverage
of the firmware's planning pipeline. Other examples have not been migrated.

Run `python3 workloads/test_motion_paths.py` to compare every shared coordinate
bit-for-bit with the original g2 generator on the host, with and without
`-fsingle-precision-constant`. The test also checks the square, move count, row
positions, and final position. Target-side Marlin tests check the quantized path and
all block endpoints on both ARM cores.
