extends RefCounted
## Matched ear close-ups, in neutral face heights, anchored at the nose plane.

const OBLIQUE := 8
const SIDE := 9
const BACK := 10
const CREST := 11
const LOBE := 12
const FRONT := 13
const ABOVE := 14
const BELOW := 15
const RETURN := 16
const UPPER := 17
const LOWER := 18
const LOBE_FRONT := 19
const TAPER := 20
const REVEAL := 21
const LABELS := ["斜耳", "耳侧", "耳背", "耳轮", "耳垂", "耳前", "俯耳", "仰耳", "后耳根"]
const ENDS := ["上耳根", "下耳根", "耳垂正视"]
const VIEWS := [
	Vector2(-39, 3),
	Vector2(-90, 0),
	Vector2(-123, -5),
	Vector2(-54, 6),
	Vector2(-48, -9),
	Vector2(-6, 0),
	Vector2(-65, 15),
	Vector2(-65, -15),
	Vector2(-135, 0),
	Vector2(-90, 0),
	Vector2(-90, 0),
	Vector2.ZERO,
	Vector2(-90, 0),
	Vector2(-123, -9),
]
var sign_x := 1.0


func angle(slot: int) -> Vector2:
	return VIEWS[slot - OBLIQUE] * Vector2(sign_x, 1)


func zoom(slot: int) -> float:
	if slot == REVEAL:
		return 1.8
	if slot == TAPER:
		return 6.15
	if slot in [UPPER, LOWER, LOBE_FRONT]:
		return 9.4
	if slot == RETURN:
		return 5.1
	return 5.85 if slot in [CREST, LOBE] else 3.26


func center(slot: int, degrees: Vector2) -> Vector3:
	var anchor := Vector3(0.375, -0.099, -0.238)
	if slot == CREST:
		anchor = Vector3(0.414, 0.002, -0.241)
	elif slot == LOBE or slot == RETURN:
		anchor = Vector3(0.339, -0.194, -0.221)
	elif slot == UPPER:
		anchor = Vector3(0.405, 0.021, -0.229)
	elif slot in [LOWER, LOBE_FRONT]:
		# Pivot in place: an inward collapse must not be hidden by recentering.
		anchor = Vector3(0.333, -0.208, -0.211)
	elif slot == TAPER:
		# Include the handoff above the lobe as well as the entire underside.
		anchor = Vector3(0.355, -0.171, -0.228)
	anchor.x *= sign_x
	var euler := Vector3(deg_to_rad(degrees.y), deg_to_rad(degrees.x), 0)
	return Basis.from_euler(euler) * anchor
