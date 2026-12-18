// JSON.parse alone hides duplicate keys. For an already parsed score, scan
// whole strings so escaped field names, quotes and braces keep their offsets.
export function scoreFields(text: string) {
  const owners: { at: number; keys: Set<string> }[] = [];
  const fields: { key: string; owner: number; start: number; value: number }[] =
    [];
  for (const token of text.matchAll(/"(?:[^"\\]|\\.)*"(?:\s*:\s*)?|[{}]/g)) {
    const raw = token[0];
    if (raw === "{") owners.push({ at: token.index, keys: new Set() });
    else if (raw === "}") owners.pop();
    else if (!raw.endsWith('"')) {
      const key: string = JSON.parse(raw.slice(0, raw.lastIndexOf(":")));
      const owner = owners.at(-1)!;
      if (owner.keys.has(key))
        throw new Error("乐谱字段重复，请先检查源码：" + key);
      owner.keys.add(key);
      fields.push({
        key,
        owner: owner.at,
        start: token.index,
        value: token.index + raw.length,
      });
    }
  }
  return fields;
}
