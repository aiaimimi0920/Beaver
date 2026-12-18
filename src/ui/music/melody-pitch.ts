import type { Melody, Note } from "./melody-grid";

// Display only. Matches the scale degrees in score.rs and the lead's
// octave in arrangement.rs. The editor never synthesizes a reference tone.
const scales = {
  major: [0, 2, 4, 5, 7, 9, 11],
  minor: [0, 2, 3, 5, 7, 8, 10],
  dorian: [0, 2, 3, 5, 7, 9, 10],
};
const labels = { major: "大调", minor: "自然小调", dorian: "多利亚" };
const names = ["C", "C♯", "D", "D♯", "E", "F", "F♯", "G", "G♯", "A", "A♯", "B"];

function key(score: Melody, degree: number) {
  return (
    score.tonic + scales[score.scale][degree % 7]! + 12 * Math.floor(degree / 7)
  );
}

export function keyName(score: Melody) {
  return names[score.tonic % 12] + " " + labels[score.scale];
}

export function pitchName(score: Melody, degree: number) {
  const pitch = key(score, degree) + 12;
  return names[pitch % 12]! + (Math.floor(pitch / 12) - 1);
}

export function triad(score: Melody, root: number) {
  const base = key(score, root);
  const third = key(score, root + 2);
  const fifth = key(score, root + 4);
  const suffix = fifth - base === 6 ? "dim" : third - base === 3 ? "m" : "";
  const tones = [base, third, fifth].map((k) => names[k % 12]!);
  return { symbol: tones[0] + suffix, tones };
}

export function sounding(notes: Note[], step: number) {
  return notes.findIndex(([at, , length]) => step >= at && step < at + length);
}

// Show differences in written timing and sounding pitches, including a
// retrigger on a sustained pitch. Never infer identical audio from this.
function columns(score: Melody, bar: number) {
  const { melody } = score.bars[bar]!;
  const data = Array<string>(16).fill("");
  for (const [at, degree, length] of melody)
    data.fill(at + ":" + key(score, degree), at, at + length);
  return data;
}

export function compareMelody(before: Melody, after: Melody) {
  if (before.bars.length !== after.bars.length) return;
  return after.bars.map(({ root }, i) => {
    const old = before.bars[i]!;
    const a = columns(before, i);
    const b = columns(after, i);
    const steps = a.flatMap((v, k) => (v !== b[k] ? [k] : []));
    const from = triad(before, old.root).symbol;
    const to = triad(after, root).symbol;
    const chord = from === to ? undefined : from + " → " + to;
    return { steps, chord, changed: !!chord || steps.length > 0 };
  });
}

export type Difference = NonNullable<ReturnType<typeof compareMelody>>[number];
