/**
 * Lists user-visible prose in the dashboard's code that contains a technical term (plain-language audit).
 * Prose = JSX text and string/template literals with at least one space. Identifiers and keys are skipped.
 * Usage: node scripts/prose-terms.mjs [term-regex]   (default: the terms in docs/glossary.md)
 */
import fs from "node:fs";
import path from "node:path";
import ts from "typescript";

const ROOTS = ["app", "components", "lib"];
const DEFAULT = /\b(Laya|JAIS|LLM|NDCG@?\d*|naive baseline|Ridge|residual|Holm|bootstrap|walk-forward|ablation|M[0-6]|guardrails?|POC|sentiment|confidence interval|NLP|proof of concept|p-value|Spearman|standard deviation)\b/i;
const re = process.argv[2] ? new RegExp(process.argv[2], "i") : DEFAULT;

function* files(dir) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) yield* files(p);
    else if (/\.(tsx?|mts)$/.test(e.name) && !/\.(test|spec|dev)\.tsx?$/.test(e.name)) yield p;
  }
}

export function prose(file) {
  const src = fs.readFileSync(file, "utf8");
  const sf = ts.createSourceFile(file, src, ts.ScriptTarget.Latest, true, file.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
  const out = [];
  const visit = (n) => {
    let text = null;
    if (ts.isJsxText(n)) text = n.text.replace(/\s+/g, " ").trim();
    else if (ts.isStringLiteral(n) || ts.isNoSubstitutionTemplateLiteral(n)) text = n.text;
    else if (ts.isTemplateExpression(n)) text = [n.head.text, ...n.templateSpans.map((s) => "${…}" + s.literal.text)].join("");
    const isImport = n.parent && (ts.isImportDeclaration(n.parent) || ts.isExportDeclaration(n.parent));
    if (text && / /.test(text.trim()) && !isImport) out.push({ line: sf.getLineAndCharacterOfPosition(n.getStart()).line + 1, text });
    if (!ts.isTemplateExpression(n)) ts.forEachChild(n, visit);
    else n.templateSpans.forEach((s) => ts.forEachChild(s.expression, visit));
  };
  visit(sf);
  return out;
}

if (import.meta.url === `file:///${process.argv[1].replace(/\\/g, "/")}` || process.argv[1].endsWith("prose-terms.mjs")) {
  let n = 0;
  for (const root of ROOTS) for (const f of files(root)) {
    if (f.includes(`components${path.sep}dalil${path.sep}mascot`)) continue;
    for (const p of prose(f)) if (re.test(p.text)) { n++; console.log(`${f.replace(/\\/g, "/")}:${p.line}\t${p.text.slice(0, 220)}`); }
  }
  console.error(`${n} prose strings`);
}
