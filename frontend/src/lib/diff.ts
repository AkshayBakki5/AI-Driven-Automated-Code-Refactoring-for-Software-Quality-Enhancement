export type AlignedRow =
  | { type: "equal"; oldLine: number; newLine: number; text: string }
  | { type: "remove"; oldLine: number; newLine: null; text: string }
  | { type: "add"; oldLine: null; newLine: number; text: string }
  | { type: "replace"; oldLine: number; newLine: number; oldText: string; newText: string };

function lcsTable(a: string[], b: string[]) {
  const table = Array.from({ length: a.length + 1 }, () => Array<number>(b.length + 1).fill(0));
  for (let i = 1; i <= a.length; i += 1) {
    for (let j = 1; j <= b.length; j += 1) {
      table[i][j] = a[i - 1] === b[j - 1]
        ? table[i - 1][j - 1] + 1
        : Math.max(table[i - 1][j], table[i][j - 1]);
    }
  }
  return table;
}

export function alignDiff(before: string, after: string): AlignedRow[] {
  const oldLines = before.replace(/\r\n/g, "\n").split("\n");
  const newLines = after.replace(/\r\n/g, "\n").split("\n");
  const table = lcsTable(oldLines, newLines);
  const raw: Array<{ type: "equal" | "remove" | "add"; oldIndex: number | null; newIndex: number | null; text: string }> = [];
  let i = oldLines.length;
  let j = newLines.length;
  while (i > 0 || j > 0) {
    if (i > 0 && j > 0 && oldLines[i - 1] === newLines[j - 1]) {
      raw.push({ type: "equal", oldIndex: i - 1, newIndex: j - 1, text: oldLines[i - 1] });
      i -= 1; j -= 1;
    } else if (j > 0 && (i === 0 || table[i][j - 1] >= table[i - 1][j])) {
      raw.push({ type: "add", oldIndex: null, newIndex: j - 1, text: newLines[j - 1] });
      j -= 1;
    } else {
      raw.push({ type: "remove", oldIndex: i - 1, newIndex: null, text: oldLines[i - 1] });
      i -= 1;
    }
  }
  raw.reverse();

  const rows: AlignedRow[] = [];
  let index = 0;
  while (index < raw.length) {
    if (raw[index].type === "equal") {
      const item = raw[index];
      rows.push({ type: "equal", oldLine: item.oldIndex! + 1, newLine: item.newIndex! + 1, text: item.text });
      index += 1;
      continue;
    }
    const removed: typeof raw = [];
    const added: typeof raw = [];
    while (index < raw.length && raw[index].type !== "equal") {
      if (raw[index].type === "remove") removed.push(raw[index]);
      else added.push(raw[index]);
      index += 1;
    }
    const pairs = Math.max(removed.length, added.length);
    for (let pair = 0; pair < pairs; pair += 1) {
      if (removed[pair] && added[pair]) {
        rows.push({
          type: "replace",
          oldLine: removed[pair].oldIndex! + 1,
          newLine: added[pair].newIndex! + 1,
          oldText: removed[pair].text,
          newText: added[pair].text,
        });
      } else if (removed[pair]) {
        rows.push({ type: "remove", oldLine: removed[pair].oldIndex! + 1, newLine: null, text: removed[pair].text });
      } else if (added[pair]) {
        rows.push({ type: "add", oldLine: null, newLine: added[pair].newIndex! + 1, text: added[pair].text });
      }
    }
  }

  return rows;
}
