import assert from "node:assert/strict";
import fs from "node:fs/promises";

// Keep the template playable without a DLL. Only music.attach installs one.
// The project gets its own editable score, not a reference to Beaver's files.
export async function nightbarMusic() {
  const score = JSON.parse(
    await fs.readFile("resources/music/rain.bmus", "utf8"),
  );
  const arrangement = score.performance;
  assert.equal(score.format, "beaver.music/2");
  assert(!("bindings" in arrangement || "mixer" in arrangement));
  arrangement.mixer = {
    music: 78,
    ambience: 65,
    effects: 84,
    duck: 35,
    recover: 210,
  };
  // Never make an essential change of state depend on a free effect voice.
  arrangement.bindings = [
    { signal: "customer", state: "explore", range: [35, 75] },
    { signal: "pour", cue: "pickup" },
    { signal: "mistake", state: "tension", section: "clouds", range: [95, 95] },
    { signal: "clink", cue: "step" },
    {
      signal: "satisfied",
      state: "explore",
      section: "courtyard",
      range: [45, 80],
    },
    { signal: "cheers", cue: "combo" },
    { signal: "dawn", state: "explore", section: "porch", range: [15, 15] },
    { signal: "last_call", cue: "arrival" },
  ];
  return JSON.stringify(score, null, 2) + "\n";
}
