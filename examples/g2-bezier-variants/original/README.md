# Original initialization

Build the live g2 initialization without changing its arithmetic. The extraction
only renames the function and forces an out-of-line call for measurement.

From this directory, run `../run-one.sh m3 original` or
`../run-one.sh m7 original`. Outputs stay under
`build/g2-bezier-variants/<cpu>/original/`, not the earlier fixture's build tree.
