export const drumNames: Record<string, string> = {
  ".": "休止",
  k: "底鼓",
  s: "军鼓",
  h: "镲",
};

// Only locate existing literal drum cells. Preserve every other character,
// including indentation, note spelling and the rest of the user's draft.
export function scoreGrid(source: string) {
  if (source.length > 32768) return;
  let score;
  try {
    score = JSON.parse(source);
  } catch {
    return;
  }
  if (
    !["beaver.music/1", "beaver.music/2"].includes(score?.format) ||
    !Array.isArray(score.bars) ||
    score.bars.length < 1 ||
    score.bars.length > 32 ||
    !Number.isInteger(score.bpm)
  )
    return;
  const matches = [...source.matchAll(/"drums"\s*:\s*"([.ksh]{16})"/g)];
  if (
    matches.length !== score.bars.length ||
    matches.some((m, i) => score.bars[i]?.drums !== m[1])
  )
    return;
  const bars = matches.map((m) => ({
    offset: m.index + m[0].length - 17,
    pattern: m[1]!,
  }));
  return { bars, bpm: score.bpm as number };
}

export function cycleDrum(source: string, bar: number, step: number) {
  const row = scoreGrid(source)?.bars[bar];
  if (!row || !Number.isInteger(step) || step < 0 || step >= 16)
    throw new Error("鼓点位置无效");
  const at = row.offset + step;
  const next = "ksh."[".ksh".indexOf(row.pattern[step]!)]!;
  return source.slice(0, at) + next + source.slice(at + 1);
}
