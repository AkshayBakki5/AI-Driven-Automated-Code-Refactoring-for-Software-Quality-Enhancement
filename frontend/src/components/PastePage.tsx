import { useRef, useState } from "react";
import { submitBaselineScan } from "@/api";
import type { ScanResponse } from "@/types";

interface Props {
  source: string;
  moduleName: string;
  onSourceChange: (source: string) => void;
  onModuleNameChange: (name: string) => void;
  onVerified: (scan: ScanResponse, source: string, filename: string) => void;
}

export function PastePage({
  source,
  moduleName,
  onSourceChange,
  onModuleNameChange,
  onVerified,
}: Props) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const sourceInput = useRef<HTMLInputElement>(null);

  async function readPythonFile(file: File) {
    if (!file.name.toLowerCase().endsWith(".py")) {
      setError("Choose a .py file.");
      return;
    }
    try {
      const text = await file.text();
      onModuleNameChange(file.name);
      onSourceChange(text);
      setError("");
    } catch {
      setError("Could not read that file. Choose a .py file and try again.");
    }
  }

  async function verify() {
    if (!source.trim()) return;
    setBusy(true);
    setError("");
    try {
      const scan = await submitBaselineScan({
        module_name: moduleName,
        source_code: source,
      });
      onVerified(scan, source, moduleName);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The scan failed.");
    } finally {
      setBusy(false);
    }
  }

  const lineCount = source ? source.split("\n").length : 0;

  return (
    <main className="paste-page">
      <h1>Check the code that handles the money.</h1>
      <p className="paste-subcopy">Paste or upload a Python file. We’ll find the smells.</p>

      <section
        className="workspace"
        onDragOver={(event) => event.preventDefault()}
        onDrop={(event) => {
          event.preventDefault();
          const file = event.dataTransfer.files[0];
          if (file) void readPythonFile(file);
        }}
      >
        <div className="editor-shell">
          <div className="line-rail" aria-hidden="true">
            {Array.from({ length: Math.max(lineCount, 1) }, (_, index) => (
              <span key={index}>{index + 1}</span>
            ))}
          </div>
          <textarea
            value={source}
            onChange={(event) => onSourceChange(event.target.value)}
            aria-label="Python source"
            placeholder="Paste Python code here or upload a .py file."
            spellCheck={false}
          />
        </div>
        <div className="workspace-footer">
          <input
            ref={sourceInput}
            type="file"
            accept=".py,text/x-python"
            hidden
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) void readPythonFile(file);
              event.target.value = "";
            }}
          />
          <button
            type="button"
            className="button button-secondary"
            onClick={() => sourceInput.current?.click()}
          >
            Upload .py
          </button>
        </div>
      </section>

      {error && <p className="inline-error" role="alert">{error}</p>}
      <button
        type="button"
        className="button button-primary verify-button"
        disabled={!source.trim() || busy}
        onClick={verify}
      >
        {busy ? <span className="spinner" aria-label="Checking code" /> : "Verify code"}
      </button>
    </main>
  );
}
