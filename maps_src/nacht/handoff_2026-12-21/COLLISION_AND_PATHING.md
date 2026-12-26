# Collision and zombie pathing review

The existing render zones are visual-only. The reference Nacht script loads scripted floor heights, stair height snapping, wall and locked-door blockers, and a waypoint graph for zombie movement. It also names a separate physics tile payload, `bw_own_nacht_coll106c`. The collision reference ZIP contains source and documentation. The named tile payload and a complete set of standalone Nacht map zones were absent from the supplied materials.

## Recorded offline simulation

| Door state | Reachable nodes | Eligible spawn windows |
| --- | ---: | ---: |
| All closed | 53 of 175 | 5 of 12 |
| All open | 175 of 175 | 9 of 12 |

All 12 window nodes are reachable with every door open. Three fall at or beyond the simulator's spawn-distance cutoff of 16 graph steps. The graph has no walk islands or teleport-only nodes in this simulation. These checks exercised waypoint reachability. Physical collision, stair transitions and in-engine zombie movement remain unverified.

## Starts, alignment and rounds

The reference has four player starts, yaw 180, and a primary local start at `(-418, 315, 14)`. Its nearest graph node is 49.6 units away. The current visual test anchors geometry relative to a player spawning on Ashes. The reference uses a fixed frame and 65 look-model names with zero exact matches against the current 63 model names. Verify the coordinate transform using the start area, both floors, walls, stairs and door thresholds before using those starts or building a new collision artifact.

The hosted reference pauses stock round spawning, waits for its play state, then advances a custom round loop and spawns zombies using the waypoint and window data. For the native entry, bring up the level, collision and spawn points before enabling the single round controller. Use the offline test to confirm closed-door blockers, stair traversal, and the first round transition.
