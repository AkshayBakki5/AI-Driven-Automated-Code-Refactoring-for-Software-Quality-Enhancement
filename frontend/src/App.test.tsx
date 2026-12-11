import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";

const sourceCode = "def total(value, future_loyalty_tag=None):\n    return value + 42\n";

const findings = [
  {
    finding_id: "r1",
    rule_id: "R1",
    line: 2,
    column: 20,
    symbol: "total",
    severity: "medium",
    reason: "Numeric literal 42 is embedded in logic; extract a named constant.",
    source: "ast",
    high_risk: false,
    tier: "tier1_deterministic",
    debt_minutes: 5,
    auto_fixable: true,
  },
  {
    finding_id: "r4",
    rule_id: "R4",
    line: 1,
    column: 20,
    symbol: "future_loyalty_tag",
    severity: "low",
    reason: "Unused function argument: future_loyalty_tag",
    source: "ruff",
    high_risk: false,
    tier: "tier1_deterministic",
    debt_minutes: 5,
    auto_fixable: true,
  },
];

const metrics = {
  max_cc: 2,
  mi: 70,
  sloc: 2,
  smell_count: 2,
  sqale_debt_minutes: 10,
};

function jsonResponse(body: unknown, ok = true, status = 200) {
  const text = JSON.stringify(body);
  return {
    ok,
    status,
    json: async () => body,
    text: async () => text,
  } as Response;
}

function createFetchMock({
  ollamaRunning = true,
  noFindings = false,
  scanFails = false,
} = {}) {
  let scannedModule = "code.py";
  return vi.fn((input: string, init?: RequestInit) => {
    if (input === "/health") return Promise.resolve(jsonResponse({ status: "ok" }));
    if (input === "/api/ollama/status") {
      return Promise.resolve(jsonResponse({
        running: ollamaRunning,
        base_url: "http://127.0.0.1:11434",
        models: ollamaRunning ? ["qwen2.5-coder:3b"] : [],
        recommended_model: ollamaRunning ? "qwen2.5-coder:3b" : null,
        error: null,
      }));
    }
    if (input === "/api/scan") {
      if (scanFails) {
        return Promise.resolve(jsonResponse(
          { detail: "Invalid Python syntax at line 1." },
          false,
          422,
        ));
      }
      const body = JSON.parse(String(init?.body)) as {
        module_name: string;
        source_code: string;
        test_module_name?: string;
        test_source_code?: string;
      };
      scannedModule = body.module_name;
      return Promise.resolve(jsonResponse({
        snapshot_id: "baseline-123",
        module_name: body.module_name,
        test_module_name: null,
        has_test_module: false,
        metrics: { max_cc: 2, mi: 70, sloc: 2 },
        findings: noFindings ? [] : findings,
        total_smells: noFindings ? 0 : findings.length,
      }));
    }
    if (input === "/api/refactor/verify") {
      const body = JSON.parse(String(init?.body)) as {
        run_mode: "tier1_only" | "ollama_verified";
        selected_smell_ids: string[];
      };
      return Promise.resolve(jsonResponse({
        verification_id: "verification-123",
        snapshot_id: "baseline-123",
        module_name: scannedModule,
        selected_smell_ids: body.selected_smell_ids,
        selected_smells_fixed: ["R1"],
        run_mode: body.run_mode,
        model_used: body.run_mode === "ollama_verified" ? "qwen2.5-coder:3b" : null,
        verdict: "Accepted",
        candidate_source: sourceCode.replace("42", "TOTAL_OFFSET"),
        diff_hunks: [],
        audit_log: [],
        metrics_before: metrics,
        metrics_after: { ...metrics, mi: 72, smell_count: 1, sqale_debt_minutes: 5 },
        pytest: null,
        excluded_symbols_preserved: true,
        engine_attribution: "tier1_deterministic",
        rollback_reason: null,
        duration_ms: 12,
      }));
    }
    return Promise.reject(new Error(`Unexpected request: ${input}`));
  });
}

async function openReview(fetchMock = createFetchMock()) {
  vi.stubGlobal("fetch", fetchMock);
  render(<App />);
  fireEvent.change(screen.getByRole("textbox", { name: "Python source" }), {
    target: { value: sourceCode },
  });
  fireEvent.click(screen.getByRole("button", { name: "Verify code" }));
  await screen.findByRole("heading", { name: "Review issues" });
  return fetchMock;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("single-file workbench", () => {
  it("keeps Page 1 to paste/upload and Verify code", async () => {
    const fetchMock = createFetchMock();
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);

    expect(await screen.findByText("API connected")).toBeTruthy();
    expect(screen.getByRole("navigation", { name: "Workflow" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Verify code" }).hasAttribute("disabled")).toBe(true);
    expect(screen.getByRole("button", { name: "Upload .py" })).toBeTruthy();
    expect(screen.getByRole("textbox", { name: "Python source" })).toBeTruthy();
    expect(screen.queryByLabelText("Module")).toBeNull();
    expect(screen.queryByLabelText("Load sample")).toBeNull();
    expect(screen.queryByRole("button", { name: "Attach test .py" })).toBeNull();
    expect(fetchMock.mock.calls.some(([url]) => url === "/api/samples")).toBe(false);
  });

  it("scans pasted source as code.py without asking for symbol names or tests", async () => {
    const fetchMock = createFetchMock();
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);
    fireEvent.change(screen.getByRole("textbox", { name: "Python source" }), {
      target: { value: sourceCode },
    });
    fireEvent.click(screen.getByRole("button", { name: "Verify code" }));

    expect(await screen.findByRole("heading", { name: "Review issues" })).toBeTruthy();
    const call = fetchMock.mock.calls.find(([url]) => url === "/api/scan");
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({
      module_name: "code.py",
      source_code: sourceCode,
    });
    expect(screen.queryByText("Unused variables and imports")).toBeTruthy();
  });

  it("uses an uploaded filename for the refactored download", async () => {
    const fetchMock = createFetchMock();
    vi.stubGlobal("fetch", fetchMock);
    const { container } = render(<App />);
    const file = new File([sourceCode], "uploaded_module.py", { type: "text/x-python" });
    Object.defineProperty(file, "text", { value: () => Promise.resolve(sourceCode) });
    const input = container.querySelector<HTMLInputElement>('input[type="file"]');
    expect(input).not.toBeNull();
    fireEvent.change(input as HTMLInputElement, { target: { files: [file] } });
    await waitFor(() => {
      expect((screen.getByRole("textbox", { name: "Python source" }) as HTMLTextAreaElement).value)
        .toBe(sourceCode);
    });
    fireEvent.click(screen.getByRole("button", { name: "Verify code" }));
    await screen.findByRole("heading", { name: "Review issues" });
    fireEvent.click(screen.getByRole("button", { name: "Refactor 2 changes" }));
    await screen.findByRole("heading", { name: "Present code" });

    vi.stubGlobal("URL", {
      createObjectURL: vi.fn(() => "blob:test"),
      revokeObjectURL: vi.fn(),
    });
    const downloads: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      downloads.push(this.download);
    });
    fireEvent.click(screen.getByRole("button", { name: "Download .py" }));
    expect(downloads).toEqual(["uploaded_module_refactored.py"]);
  });

  it("offers only LLM and Offline modes and sends the selected API mode", async () => {
    const fetchMock = await openReview();
    expect(screen.getByRole("button", { name: "LLM" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("button", { name: "Offline (LibCST)" })).toBeTruthy();
    expect(screen.queryByRole("combobox", { name: "Mode" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Offline (LibCST)" }));
    fireEvent.click(screen.getByRole("button", { name: "Refactor 2 changes" }));
    await screen.findByRole("heading", { name: "Present code" });

    const call = fetchMock.mock.calls.find(([url]) => url === "/api/refactor/verify");
    expect(JSON.parse(String(call?.[1]?.body)).run_mode).toBe("tier1_only");
  });

  it("disables LLM cleanly when Ollama is offline", async () => {
    await openReview(createFetchMock({ ollamaRunning: false }));
    expect((screen.getByRole("button", { name: "LLM" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("LLM offline")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Offline (LibCST)" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("protects kept symbols and only shows categories that have findings", async () => {
    const fetchMock = await openReview();
    expect(screen.getByRole("heading", { name: "E-commerce issues" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Mutable defaults" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Keep" }));
    fireEvent.click(screen.getByRole("button", { name: "Refactor 1 changes" }));
    await screen.findByRole("heading", { name: "Present code" });

    const call = fetchMock.mock.calls.find(([url]) => url === "/api/refactor/verify");
    const body = JSON.parse(String(call?.[1]?.body));
    expect(body.excluded_symbols).toEqual(["future_loyalty_tag"]);
    expect(body.selected_smell_ids).toEqual(["r1"]);
  });

  it("keeps only Copy, Download, Next code and resets cleanly", async () => {
    await openReview();
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: vi.fn(() => Promise.resolve()) },
    });
    fireEvent.click(screen.getByRole("button", { name: "Refactor 2 changes" }));
    await screen.findByRole("heading", { name: "Present code" });

    expect(screen.getByRole("button", { name: "Copy" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Download .py" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Next code" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "CSV" })).toBeNull();
    expect(screen.queryByRole("button", { name: "JSON" })).toBeNull();
    expect(document.querySelectorAll(".result-bottom button")).toHaveLength(3);

    fireEvent.click(screen.getByRole("button", { name: "Copy" }));
    expect(await screen.findByRole("button", { name: "Copied" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Next code" }));
    expect(await screen.findByRole("heading", { name: "Check the code that handles the money." })).toBeTruthy();
    expect((screen.getByRole("textbox", { name: "Python source" }) as HTMLTextAreaElement).value).toBe("");
  });

  it("shows scan errors instead of advancing", async () => {
    vi.stubGlobal("fetch", createFetchMock({ scanFails: true }));
    render(<App />);
    fireEvent.change(screen.getByRole("textbox", { name: "Python source" }), {
      target: { value: "def broken(" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Verify code" }));
    expect(await screen.findByRole("alert")).toHaveProperty("textContent", "Invalid Python syntax at line 1.");
    expect(screen.queryByRole("heading", { name: "Review issues" })).toBeNull();
  });
});
