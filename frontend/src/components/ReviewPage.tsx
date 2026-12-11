import { useMemo, useState } from "react";
import { submitRefactorVerification } from "@/api";
import type {
  OllamaStatus,
  RefactorVerificationResponse,
  ScanResponse,
  SmellFinding,
} from "@/types";

interface Props {
  scan: ScanResponse;
  ollama: OllamaStatus | null;
  onBack: () => void;
  onVerified: (result: RefactorVerificationResponse) => void;
}

function Switch({
  checked,
  disabled,
  label,
  onChange,
}: {
  checked: boolean;
  disabled?: boolean;
  label: string;
  onChange: () => void;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      className={`spring-switch${checked ? " is-on" : ""}`}
      onClick={onChange}
    >
      <span />
    </button>
  );
}

function LedgerRow({
  finding,
  approved,
  onToggle,
}: {
  finding: SmellFinding;
  approved: boolean;
  onToggle: () => void;
}) {
  const advisory = finding.tier === "advisory_only";
  return (
    <div className={`ledger-row severity-${finding.severity}`}>
      <div className="ledger-copy">
        <div className="ledger-title">
          <strong>{finding.rule_id}</strong>
          {advisory && <span className="badge badge-advisory">Advisory only</span>}
          <span className="line-label">Line {finding.line}</span>
        </div>
        <p>{finding.reason}</p>
      </div>
      <Switch
        checked={approved}
        disabled={advisory}
        label={`${approved ? "Skip" : "Apply"} ${finding.rule_id} on line ${finding.line}`}
        onChange={onToggle}
      />
    </div>
  );
}

export function ReviewPage({ scan, ollama, onBack, onVerified }: Props) {
  const initialApproved = useMemo(
    () => new Set(scan.findings.filter((finding) => finding.auto_fixable).map((finding) => finding.finding_id)),
    [scan.findings],
  );
  const [approved, setApproved] = useState<Set<string>>(initialApproved);
  const [kept, setKept] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [mode, setMode] = useState<"ollama_verified" | "tier1_only">(
    ollama?.running ? "ollama_verified" : "tier1_only",
  );

  const ecom = scan.findings.filter((finding) =>
    ["R1", "R2", "R7", "R8", "A1", "A2"].includes(finding.rule_id),
  );
  const unused = scan.findings.filter((finding) =>
    (finding.rule_id === "R3" && (finding.reason.toLowerCase().includes("import") || finding.symbol)) ||
    finding.rule_id === "R4",
  );
  const unreachable = scan.findings.filter((finding) =>
    finding.rule_id === "R3" && finding.reason.toLowerCase().includes("unreachable"),
  );
  const mutable = scan.findings.filter((finding) => finding.rule_id === "R5");
  const idioms = scan.findings.filter((finding) => finding.rule_id === "R6");

  function toggleFinding(finding: SmellFinding) {
    if (finding.tier === "advisory_only") return;
    setApproved((current) => {
      const next = new Set(current);
      if (next.has(finding.finding_id)) next.delete(finding.finding_id);
      else next.add(finding.finding_id);
      return next;
    });
  }

  function setGroup(items: SmellFinding[], checked: boolean) {
    setApproved((current) => {
      const next = new Set(current);
      items.forEach((finding) => {
        if (finding.tier === "advisory_only") return;
        if (checked) next.add(finding.finding_id);
        else next.delete(finding.finding_id);
      });
      return next;
    });
  }

  function setKeepUnused(finding: SmellFinding, keep: boolean) {
    const symbol = finding.symbol;
    if (!symbol) return;
    setKept((current) => {
      const next = new Set(current);
      if (keep) next.add(symbol);
      else next.delete(symbol);
      return next;
    });
    setApproved((current) => {
      const next = new Set(current);
      if (keep) next.delete(finding.finding_id);
      else next.add(finding.finding_id);
      return next;
    });
  }

  const excludedSymbols = Array.from(kept);
  const selectedIds = scan.findings
    .filter((finding) => approved.has(finding.finding_id) && finding.auto_fixable)
    .filter((finding) => !finding.symbol || !kept.has(finding.symbol))
    .map((finding) => finding.finding_id);
  const skippedIds = scan.findings
    .filter((finding) => !selectedIds.includes(finding.finding_id))
    .map((finding) => finding.finding_id);

  async function refactor() {
    setBusy(true);
    setError("");
    const runMode = mode === "ollama_verified" && ollama?.running
      ? "ollama_verified"
      : "tier1_only";
    try {
      const result = await submitRefactorVerification({
        snapshot_id: scan.snapshot_id,
        selected_smell_ids: selectedIds,
        skipped_smell_ids: skippedIds,
        excluded_symbols: excludedSymbols,
        run_mode: runMode,
        ollama_model: runMode === "ollama_verified"
          ? ollama?.recommended_model ?? undefined
          : undefined,
      });
      onVerified(result);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Refactoring failed.");
    } finally {
      setBusy(false);
    }
  }

  const approvedCount = selectedIds.length;

  function Group({ title, items }: { title: string; items: SmellFinding[] }) {
    if (!items.length) return null;
    return (
      <section className="review-group">
        <div className="group-heading">
          <h2>{title}</h2>
          <div className="group-actions">
            <button type="button" onClick={() => setGroup(items, true)} aria-pressed={items.every((item) => approved.has(item.finding_id))}>Refactor all</button>
            <button type="button" onClick={() => setGroup(items, false)} aria-pressed={items.every((item) => !approved.has(item.finding_id))}>Skip all</button>
          </div>
        </div>
        {items.map((finding) => (
          <LedgerRow key={finding.finding_id} finding={finding} approved={approved.has(finding.finding_id)} onToggle={() => toggleFinding(finding)} />
        ))}
      </section>
    );
  }

  const hasAny =
    ecom.length > 0 || unused.length > 0 || unreachable.length > 0 ||
    mutable.length > 0 || idioms.length > 0;

  return (
    <main className="review-page">
      <div className="review-heading">
        <h1>Review issues</h1>
        <span>{scan.total_smells} findings</span>
      </div>

      {!hasAny && (
        <section className="nothing-state">
          <strong>Nothing to fix here</strong>
          <p>The scan found no supported issues in this module.</p>
        </section>
      )}

      {!scan.has_test_module && (
        <p className="mode-note">
          No tests attached. Syntax, protected-symbol, and quality checks still run.
        </p>
      )}

      {ecom.length > 0 && (
        <section className="review-group">
          <div className="group-heading"><h2>E-commerce issues</h2></div>
          {ecom.map((finding) => (
            <LedgerRow key={finding.finding_id} finding={finding} approved={approved.has(finding.finding_id)} onToggle={() => toggleFinding(finding)} />
          ))}
        </section>
      )}

      {unused.length > 0 && (
        <section className="review-group">
          <div className="group-heading"><h2>Unused variables and imports</h2></div>
          {unused.map((finding) => (
            <div className="unused-row" key={finding.finding_id}>
              <div>
                <strong>{finding.symbol ?? "Unnamed item"}</strong>
                <span>Line {finding.line} · {finding.rule_id === "R3" ? "Import" : "Unused item"}</span>
              </div>
              <div className="segmented segmented-small" aria-label={`Protect ${finding.symbol ?? "item"}`}>
                <button type="button" aria-pressed={!kept.has(finding.symbol ?? "")} onClick={() => setKeepUnused(finding, false)}>Remove</button>
                <button type="button" aria-pressed={kept.has(finding.symbol ?? "")} onClick={() => setKeepUnused(finding, true)}>Keep</button>
              </div>
            </div>
          ))}
        </section>
      )}

      <Group title="Unreachable code" items={unreachable} />
      <Group title="Mutable defaults" items={mutable} />
      <Group title="Non-idiomatic patterns" items={idioms} />

      {error && <p className="inline-error" role="alert">{error}</p>}

      <div className="review-bottom">
        <button type="button" className="button button-quiet" onClick={onBack}>Back</button>
        <div className="mode-control">
          <div className="segmented mode-toggle" role="group" aria-label="Refactor mode">
            <button
              type="button"
              aria-pressed={mode === "ollama_verified"}
              disabled={!ollama?.running}
              onClick={() => setMode("ollama_verified")}
            >
              LLM
            </button>
            <button
              type="button"
              aria-pressed={mode === "tier1_only"}
              onClick={() => setMode("tier1_only")}
            >
              Offline (LibCST)
            </button>
          </div>
          {!ollama?.running && <span className="mode-note">LLM offline</span>}
        </div>
        <button type="button" className="button button-primary" disabled={busy || approvedCount === 0} onClick={refactor}>
          {busy ? <span className="spinner" aria-label="Refactoring" /> : `Refactor ${approvedCount} changes`}
        </button>
      </div>
    </main>
  );
}
