import { useEffect, useState } from "react";
import { fetchOllamaStatus } from "@/api";
import { BrandLogo } from "@/components/BrandLogo";
import { PastePage } from "@/components/PastePage";
import { ReviewPage } from "@/components/ReviewPage";
import { ResultPage } from "@/components/ResultPage";
import type {
  OllamaStatus,
  RefactorVerificationResponse,
  ScanResponse,
} from "@/types";

type Step = "Paste" | "Review" | "Result";

export default function App() {
  const [step, setStep] = useState<Step>("Paste");
  const [healthConnected, setHealthConnected] = useState(false);
  const [ollama, setOllama] = useState<OllamaStatus | null>(null);
  const [scan, setScan] = useState<ScanResponse | null>(null);
  const [baselineSource, setBaselineSource] = useState("");
  const [moduleName, setModuleName] = useState("code.py");
  const [result, setResult] = useState<RefactorVerificationResponse | null>(null);

  useEffect(() => {
    let active = true;
    void (async () => {
      try {
        const response = await fetch("/health");
        if (!response.ok) throw new Error(`Health request failed with HTTP ${response.status}`);
        const payload = await response.json();
        if (active) setHealthConnected(payload?.status === "ok");
      } catch {
        if (active) setHealthConnected(false);
      }
    })();
    void fetchOllamaStatus()
      .then((status) => {
        if (active) setOllama(status);
      })
      .catch(() => {
        if (active) setOllama(null);
      });
    return () => {
      active = false;
    };
  }, []);

  function reset() {
    setStep("Paste");
    setScan(null);
    setBaselineSource("");
    setModuleName("code.py");
    setResult(null);
  }

  function enterReview(nextScan: ScanResponse, source: string, filename: string) {
    setScan(nextScan);
    setBaselineSource(source);
    setModuleName(filename);
    setResult(null);
    setStep("Review");
  }

  function enterResult(nextResult: RefactorVerificationResponse) {
    setResult(nextResult);
    setStep("Result");
  }

  const aiLabel = ollama?.running
    ? `Local AI: Ready (${ollama.recommended_model ?? "model"})`
    : "Local AI: Offline";

  return (
    <div className="app-shell">
      <header className="topbar">
        <BrandLogo onClick={reset} />
        <nav className="stepper" aria-label="Workflow">
          {(["Paste", "Review", "Result"] as Step[]).map((item, index) => (
            <button
              type="button"
              key={item}
              aria-current={step === item ? "step" : undefined}
              className={step === item ? "active" : ""}
              disabled={
                (item === "Review" && !scan) ||
                (item === "Result" && !result)
              }
              onClick={() => setStep(item)}
            >
              <span>{index + 1}</span>
              {item}
            </button>
          ))}
        </nav>
        <div className="status-cluster" role="status" aria-live="polite">
          <span className={healthConnected ? "status-ready" : "status-offline"}>
            <i />{healthConnected ? "API connected" : "API unavailable"}
          </span>
          <span className={ollama?.running ? "status-ready" : "status-offline"}>
            <i />{aiLabel}
          </span>
        </div>
      </header>

      {step === "Paste" && (
        <PastePage
          source={baselineSource}
          moduleName={moduleName}
          onSourceChange={setBaselineSource}
          onModuleNameChange={setModuleName}
          onVerified={enterReview}
        />
      )}
      {step === "Review" && scan && (
        <ReviewPage
          scan={scan}
          ollama={ollama}
          onBack={() => setStep("Paste")}
          onVerified={enterResult}
        />
      )}
      {step === "Result" && result && (
        <ResultPage
          baselineSource={baselineSource}
          sourceFilename={moduleName}
          result={result}
          onNext={reset}
        />
      )}
    </div>
  );
}
