import type {
  OllamaStatus,
  RefactorVerificationResponse,
  ScanResponse,
  VerificationRunMode,
} from "@/types";

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

async function request(path: string, init?: RequestInit): Promise<unknown> {
  const response = await fetch(path, init);
  const text = await response.text();
  let payload: unknown = null;
  try {
    payload = text ? JSON.parse(text) : null;
  } catch {
    if (!response.ok) throw new Error(`Request failed with HTTP ${response.status}`);
  }
  if (!response.ok) {
    throw new Error(
      record(payload) && typeof payload.detail === "string"
        ? payload.detail
        : `Request failed with HTTP ${response.status}`,
    );
  }
  return payload;
}

export async function submitBaselineScan(requestBody: {
  module_name: string;
  source_code: string;
}): Promise<ScanResponse> {
  const payload = await request("/api/scan", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(requestBody),
  });
  if (!record(payload) || !Array.isArray(payload.findings)) {
    throw new Error("The scan endpoint returned an unexpected response.");
  }
  return payload as unknown as ScanResponse;
}

export async function fetchOllamaStatus(): Promise<OllamaStatus> {
  const payload = await request("/api/ollama/status");
  if (!record(payload)) throw new Error("The Local AI status endpoint returned an unexpected response.");
  return payload as unknown as OllamaStatus;
}

export async function submitRefactorVerification(requestBody: {
  snapshot_id: string;
  selected_smell_ids: string[];
  skipped_smell_ids: string[];
  excluded_symbols: string[];
  run_mode: VerificationRunMode;
  ollama_model?: string;
}): Promise<RefactorVerificationResponse> {
  const payload = await request("/api/refactor/verify", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(requestBody),
  });
  if (!record(payload) || typeof payload.verification_id !== "string") {
    throw new Error("The verification endpoint returned an unexpected response.");
  }
  return payload as unknown as RefactorVerificationResponse;
}

