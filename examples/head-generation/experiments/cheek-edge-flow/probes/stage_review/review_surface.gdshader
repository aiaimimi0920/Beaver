shader_type spatial;
render_mode unshaded, cull_disabled, depth_draw_opaque;

uniform int wire = 0;
uniform float angle = 0.6;
uniform bool mark_changes = false;
uniform bool hide_ears = false;
uniform float blink = 0.0;
uniform float scale_mm = 1.0;
varying float movement;
varying float ear_sector;

void vertex() {
	// Physical millimetres at this pose. Never exaggerate positions.
	movement = sqrt(max(dot(CUSTOM0.xyz, vec3(1.0, blink, blink * blink)), 0.0));
	ear_sector = CUSTOM0.w;
}

void fragment() {
	if (hide_ears && ear_sector > 0.5) {
		discard;
	}
	vec3 n = normalize(NORMAL);
	vec3 sun = vec3(sin(angle) * 0.86, 0.51, cos(angle) * 0.86);
	float shade = 0.3 + 0.7 * dot(n, sun);
	float rim = pow(1.0 - clamp(abs(n.z), 0.0, 1.0), 3.0);
	vec3 clay = mix(vec3(0.054, 0.083, 0.128), vec3(0.68, 0.705, 0.73), max(0.0, shade));
	clay += vec3(0.052, 0.08, 0.115) * rim;
	if (mark_changes) {
		float fraction = clamp(movement / scale_mm, 0.0, 1.0);
		vec3 heat = mix(vec3(1.0, 0.74, 0.28), vec3(0.98, 0.085, 0.015), fraction);
		clay = mix(clay, heat, COLOR.a * 0.93);
	}
	if (wire != 0) {
		vec3 bary = vec3(UV, 1.0 - UV.x - UV.y);
		vec3 px = max(fwidth(bary), vec3(0.00001));
		vec3 edge = 1.0 - smoothstep(vec3(0.0), px * 1.05, bary);
		edge *= wire == 1 ? COLOR.rgb : vec3(1.0);
		float stroke = max(max(edge.x, edge.y), edge.z);
		clay = mix(clay, vec3(0.012, 0.045, 0.069), stroke * 0.96);
	}
	ALBEDO = clay;
}
