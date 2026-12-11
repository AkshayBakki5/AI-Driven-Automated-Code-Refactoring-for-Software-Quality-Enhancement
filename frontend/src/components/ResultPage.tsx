import { Fragment, useMemo, useState } from "react";
import { alignDiff, type AlignedRow } from "@/lib/diff";
import type { RefactorVerificationResponse } from "@/types";

interface Props {
  baselineSource: string;
  sourceFilename: string;
  result: RefactorVerificationResponse;
  onNext: () => void;
}

function downloadText(filename: string, text: string) {
  const blob = new Blob([text], { type: "text/x-python" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

export function ResultPage({ baselineSource, sourceFilename, result, onNext }: Props) {
  const [mode, setMode] = useState<"split" | "unified">("split");
  const [copied, setCopied] = useState(false);
  const rows = useMemo(
    () => alignDiff(baselineSource, result.candidate_source),
    [baselineSource, result.candidate_source],
  );
  const added = rows.filter((row) => row.type === "add" || row.type === "replace").length;
  const removed = rows.filter((row) => row.type === "remove" || row.type === "replace").length;

  async function copy() {
    await navigator.clipboard.writeText(result.candidate_source);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1500);
  }

  function downloadSource() {
    const stem = sourceFilename.replace(/\.py$/i, "");
    downloadText(
      `${stem}_refactored.py`,
      result.candidate_source,
    );
  }

  const verdictGood = result.verdict === "Accepted";
  const verdictPartial = result.verdict === "Partial Accepted";

  return (
    <main className="result-page">
      <div className="result-heading">
        <span className={`verdict-badge${verdictGood ? " good" : verdictPartial ? " amber" : " bad"}`}>
          {result.verdict === "Accepted" && "Accepted"}
          {result.verdict === "Partial Accepted" && "Partial Accepted"}
          {result.verdict === "Rolled Back" && "Rolled Back"}
        </span>
        <h1>{result.verdict === "Rolled Back" ? "Original code restored" : "Present code"}</h1>
      </div>
      {result.verdict !== "Accepted" && (
        <section className="rollback-explanation" role="alert">
          <strong>{result.verdict === "Rolled Back" ? "Why the change was not kept" : "Why some changes were not kept"}</strong>
          <p>{result.rollback_reason ?? result.audit_log.find((entry) => entry.status === "skipped_rolled_back")?.reason ?? "The candidate did not pass verification."}</p>
          <p className="rollback-test-summary">
            {result.pytest
              ? `Tests: ${result.pytest.passed} passed, ${result.pytest.failed} failed, ${result.pytest.errors} errors, ${result.pytest.skipped} skipped`
              : "No test file attached; Pytest was not run."}
          </p>
          {result.audit_log.some((entry) => entry.status === "skipped_rolled_back") && (
            <ul>
              {result.audit_log
                .filter((entry) => entry.status === "skipped_rolled_back")
                .map((entry) => <li key={entry.finding_id}><strong>{entry.rule_id}:</strong> {entry.reason}</li>)}
            </ul>
          )}
          {result.pytest?.stderr && <pre>{result.pytest.stderr}</pre>}
          {result.pytest?.stdout && result.pytest.test_pass_rate < 1 && <pre>{result.pytest.stdout}</pre>}
        </section>
      )}

      <section className="quality-strip" aria-label="Before and after metrics">
        <div className="quality-block">
          <span>Maintainability</span>
          <strong>{result.metrics_before.mi.toFixed(1)} to {result.metrics_after.mi.toFixed(1)}</strong>
          <div className="quality-track" aria-hidden="true">
            <span style={{ width: `${Math.max(0, Math.min(100, result.metrics_after.mi))}%` }} />
          </div>
        </div>
        <div><span>Complexity</span><strong>{result.metrics_before.max_cc} to {result.metrics_after.max_cc}</strong></div>
        <div><span>Changes</span><strong>+{added}, −{removed}</strong></div>
      </section>

      <section className="diff-panel">
        <div className="diff-toolbar">
          <div className="diff-title">
            <span>Previous code</span>
            <span>Present code</span>
          </div>
          <div className="segmented diff-toggle" aria-label="Diff layout">
            <button type="button" aria-pressed={mode === "split"} onClick={() => setMode("split")}>Side by side</button>
            <button type="button" aria-pressed={mode === "unified"} onClick={() => setMode("unified")}>Unified</button>
          </div>
        </div>
        <div className="diff-scroll">
          {mode === "split" ? <SplitDiff rows={rows} /> : <UnifiedDiff rows={rows} />}
        </div>
      </section>

      <div className="result-bottom">
        <button type="button" className="button button-secondary" onClick={copy}>{copied ? "Copied" : "Copy"}</button>
        <button
          type="button"
          className="button button-secondary"
          disabled={result.verdict === "Rolled Back"}
          onClick={downloadSource}
        >
          Download .py
        </button>
        <button type="button" className="button button-primary next-button" onClick={onNext}>Next code</button>
      </div>
    </main>
  );
}

function SplitDiff({ rows }: { rows: AlignedRow[] }) {
  return (
    <table className="diff-table split-table">
      <tbody>
        {rows.map((row, index) => {
          if (row.type === "replace") {
            return (
              <tr key={index}>
                <td className="line-number removed">{row.oldLine}</td>
                <td className="code-cell removed"><code>{row.oldText}</code></td>
                <td className="line-number added">{row.newLine}</td>
                <td className="code-cell added"><code>{row.newText}</code></td>
              </tr>
            );
          }
          if (row.type === "remove") {
            return (
              <tr key={index}>
                <td className="line-number removed">{row.oldLine}</td>
                <td className="code-cell removed"><code>{row.text}</code></td>
                <td className="line-number hatch" />
                <td className="code-cell hatch" />
              </tr>
            );
          }
          if (row.type === "add") {
            return (
              <tr key={index}>
                <td className="line-number hatch" />
                <td className="code-cell hatch" />
                <td className="line-number added">{row.newLine}</td>
                <td className="code-cell added"><code>{row.text}</code></td>
              </tr>
            );
          }
          return (
            <tr key={index}>
              <td className="line-number">{row.oldLine}</td>
              <td className="code-cell"><code>{row.text}</code></td>
              <td className="line-number">{row.newLine}</td>
              <td className="code-cell"><code>{row.text}</code></td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function UnifiedDiff({ rows }: { rows: AlignedRow[] }) {
  return (
    <table className="diff-table unified-table">
      <tbody>
        {rows.map((row, index) => {
          if (row.type === "replace") {
            return (
              <Fragment key={index}>
                <tr key={`old-${index}`} className="removed">
                  <td className="line-number">{row.oldLine}</td><td className="line-number" /><td className="code-cell"><code>− {row.oldText}</code></td>
                </tr>
                <tr key={`new-${index}`} className="added">
                  <td className="line-number" /><td className="line-number">{row.newLine}</td><td className="code-cell"><code>+ {row.newText}</code></td>
                </tr>
              </Fragment>
            );
          }
          if (row.type === "remove") {
            return <tr key={index} className="removed"><td className="line-number">{row.oldLine}</td><td className="line-number" /><td className="code-cell"><code>− {row.text}</code></td></tr>;
          }
          if (row.type === "add") {
            return <tr key={index} className="added"><td className="line-number" /><td className="line-number">{row.newLine}</td><td className="code-cell"><code>+ {row.text}</code></td></tr>;
          }
          return <tr key={index}><td className="line-number">{row.oldLine}</td><td className="line-number">{row.newLine}</td><td className="code-cell"><code>{row.text}</code></td></tr>;
        })}
      </tbody>
    </table>
  );
}
