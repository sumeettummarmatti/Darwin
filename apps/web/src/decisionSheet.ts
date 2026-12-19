// A spreadsheet of everyday requests: download it, fill in Decision and Reason, import it again.
// The Request ID and Version columns say exactly what was read; a request that has changed since is refused by the server.
export type Decision = { id: string; context_hash: string; decision: "approve" | "reject"; note: string };
const HEAD = ["Request", "Person", "Decision (approve or reject)", "Reason", "Request ID", "Version"];

// A cell that starts like a formula is kept as text, so opening the sheet can never run anything.
const cell = (v: string) => `"${(/^[=+\-@\t\r]/.test(v) ? "'" + v : v).replace(/"/g, '""')}"`;

export function saveSheet(items: any[]) {
  const rows = items.map((i) => [i.question, i.packet?.subject?.display_name || "", "", "", i.id, i.context_hash]);
  const text = "\ufeff" + [HEAD, ...rows].map((r) => r.map((v) => cell(String(v))).join(",")).join("\r\n");
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
  link.download = "requests-to-decide.csv";
  link.click();
  URL.revokeObjectURL(link.href);
}

function cells(text: string): string[][] {
  const rows: string[][] = [[""]];
  let quoted = false;
  for (let n = 0; n < text.length; n++) {
    const c = text[n], row = rows[rows.length - 1];
    if (quoted) { if (c !== '"') row[row.length - 1] += c; else if (text[n + 1] === '"') { row[row.length - 1] += c; n++; } else quoted = false; }
    else if (c === '"') quoted = true;
    else if (c === ",") row.push("");
    else if (c === "\n") rows.push([""]);
    else if (c !== "\r") row[row.length - 1] += c;
  }
  return rows.filter((r) => r.some((v) => v.trim()));
}

/** The decisions in a filled-in sheet, or a sentence saying what is wrong with it. Rows left blank are skipped. */
export function readDecisions(text: string): Decision[] | string {
  const [head = [], ...rows] = cells(text.replace(/^\ufeff/, ""));
  const at = HEAD.map((h) => head.findIndex((x) => x.trim().toLowerCase() === h.toLowerCase()));
  if (at.slice(2).some((i) => i < 0)) return "That isn't the sheet you downloaded here. Download it again and fill in the Decision column.";
  const out: Decision[] = [];
  for (const [n, r] of rows.entries()) {
    const decision = (r[at[2]] || "").trim().toLowerCase();
    if (!decision) continue;
    if (decision !== "approve" && decision !== "reject") return `Row ${n + 2}: write approve or reject, not "${decision}".`;
    out.push({ decision, note: (r[at[3]] || "").trim(), id: (r[at[4]] || "").trim(), context_hash: (r[at[5]] || "").trim() });
  }
  return out.length ? out : "No decisions are filled in yet.";
}
