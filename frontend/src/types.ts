export type RuleTier = "tier1_deterministic" | "tier2_scoped_ai" | "advisory_only";

export interface SmellFinding {
  finding_id: string;
  rule_id: string;
  line: number;
  symbol: string | null;
  severity: "low" | "medium" | "high";
  reason: string;
  tier: RuleTier;
  auto_fixable: boolean;
}

export interface ScanResponse {
  snapshot_id: string;
  has_test_module: boolean;
  findings: SmellFinding[];
  total_smells: number;
}

export type VerificationRunMode = "tier1_only" | "ollama_verified";

export interface OllamaStatus {
  running: boolean;
  recommended_model: string | null;
}

export interface RefactorVerificationResponse {
  verdict: "Accepted" | "Partial Accepted" | "Rolled Back";
  candidate_source: string;
  audit_log: Array<{
    finding_id: string;
    rule_id: string;
    status: "committed" | "skipped_rolled_back";
    reason: string;
  }>;
  metrics_before: {
    max_cc: number;
    mi: number;
  };
  metrics_after: {
    max_cc: number;
    mi: number;
  };
  pytest: {
    passed: number;
    failed: number;
    errors: number;
    skipped: number;
    test_pass_rate: number;
    stdout: string;
    stderr: string;
  } | null;
  rollback_reason: string | null;
}
