import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  ArrowDownToLine, ArrowRight, CarFront, Check, ChevronDown, ClipboardList,
  FileCode2, FileText, LoaderCircle, ShieldCheck, Upload, X,
} from "lucide-react";
import { analyzeClaim, getSampleEstimate, getSamples, type Claim, type Decision } from "./api/claims";
import { Result, ResultPlaceholder } from "./components/Result";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";

export function App() {
  const [samples, setSamples] = useState<Claim[]>([]);
  const [selected, setSelected] = useState("");
  const [claim, setClaim] = useState("");
  const [estimate, setEstimate] = useState<File | null>(null);
  const [result, setResult] = useState<Decision | null>(null);
  const [previous, setPrevious] = useState<Decision | null>(null);
  const [pending, setPending] = useState<"sample" | "windshield" | "coverage" | null>(null);
  const [message, setMessage] = useState("");
  const [failed, setFailed] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const decisionPanel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    getSamples().then(items => {
      setSamples(items);
      setSelected(items[0]?.claim_id ?? "");
    }).catch(() => {
      setFailed(true);
      setMessage("Sample claims are unavailable. You can still enter a claim.");
    });
  }, []);

  function attach(file: File | null) {
    setEstimate(file);
    if (fileInput.current) fileInput.current.value = "";
  }

  async function fillSample() {
    const sample = samples.find(item => item.claim_id === selected);
    if (!sample) return;
    setPending("sample");
    setFailed(false);
    setMessage("Loading sample…");
    try {
      const file = sample.claim_id.endsWith("002") ? null : await getSampleEstimate("standard");
      setClaim(JSON.stringify(sample, null, 2));
      attach(file);
      setMessage("Sample loaded.");
    } catch (error) {
      setFailed(true);
      setMessage(error instanceof Error ? error.message : "Could not load the sample.");
    } finally {
      setPending(null);
    }
  }

  async function useWindshield() {
    setPending("windshield");
    setFailed(false);
    setMessage("");
    try {
      attach(await getSampleEstimate("windshield"));
      setMessage("Windshield estimate attached. Select Check coverage to compare.");
    } catch (error) {
      setFailed(true);
      setMessage(error instanceof Error ? error.message : "Could not load the estimate.");
    } finally {
      setPending(null);
    }
  }

  async function check(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending("coverage");
    setFailed(false);
    setMessage("Checking coverage…");
    try {
      const parsed = JSON.parse(claim) as Claim;
      const next = await analyzeClaim(parsed, estimate);
      setPrevious(result?.claim_id === next.claim_id ? result : null);
      setResult(next);
      setMessage("Coverage check complete.");
      requestAnimationFrame(() => {
        if (decisionPanel.current && decisionPanel.current.getBoundingClientRect().bottom > window.innerHeight) {
          decisionPanel.current.scrollIntoView({ block: "start" });
        }
        decisionPanel.current?.focus({ preventScroll: true });
      });
    } catch (error) {
      setFailed(true);
      setMessage(error instanceof SyntaxError ? "The claim form must contain valid JSON." :
        error instanceof Error ? error.message : "Coverage check failed. Try again.");
    } finally {
      setPending(null);
    }
  }

  return <>
    <header className="site-header">
      <div className="page-shell header-inner">
        <div className="flex items-center gap-3">
          <div className="brand-mark"><ShieldCheck size={21} aria-hidden="true" /></div>
          <div>
            <div className="brand-name">VeriClaim</div>
            <div className="brand-caption">Auto claims</div>
          </div>
        </div>
        <Badge variant="outline" className="workspace-badge">CW9 <span>Demo workspace</span></Badge>
      </div>
    </header>

    <main className="page-shell main-content">
      <div className="hero">
        <div>
          <div className="hero-context"><CarFront size={16} aria-hidden="true" /> Auto insurance</div>
          <h1>Check claim coverage</h1>
          <p>Submit a claim and repair estimate to see the decision and the evidence behind it.</p>
        </div>
      </div>

      <div className="workspace">
        <Card className="workspace-card">
          <CardHeader className="panel-head">
            <div className="section-icon"><ClipboardList size={19} aria-hidden="true" /></div>
            <div>
              <CardTitle>Claim details</CardTitle>
              <CardDescription>Load a synthetic example or enter your claim.</CardDescription>
            </div>
          </CardHeader>
          <CardContent className="panel-content">
            <form onSubmit={check}>
              <fieldset disabled={pending !== null} className="grid min-w-0 gap-5">
                <div className="sample-box">
                  <Label htmlFor="sample">Sample claim</Label>
                  <div className="sample-actions">
                    <div className="select-wrap">
                      <select id="sample" value={selected} onChange={event => setSelected(event.target.value)}>
                        {samples.length === 0 && <option value="">No samples loaded</option>}
                        {samples.map(item => <option key={item.claim_id}>{item.claim_id}</option>)}
                      </select>
                      <ChevronDown size={15} aria-hidden="true" />
                    </div>
                    <Button type="button" variant="outline" disabled={!samples.length} onClick={fillSample}>
                      {pending === "sample" ? <LoaderCircle className="animate-spin" /> : <ArrowDownToLine />}
                      Load sample claim
                    </Button>
                  </div>
                </div>

                <div className="grid gap-2">
                  <Label htmlFor="claim" className="flex items-center gap-2">
                    <FileCode2 size={15} aria-hidden="true" /> Claim form <span className="field-note">JSON</span>
                  </Label>
                  <Textarea id="claim" className="claim-editor" rows={9} required value={claim}
                    placeholder={'{\n  "claim_id": "CLM-SYN-001",\n  "policy_id": "POL-SYN-AUTO-001",\n  "incident": { … }\n}'}
                    onChange={event => setClaim(event.target.value)} />
                </div>

                <div className="grid gap-2">
                  <Label htmlFor="estimate">Repair estimate <span className="field-note">Optional</span></Label>
                  <input id="estimate" ref={fileInput} className="sr-only" tabIndex={-1} type="file" accept=".txt,.pdf"
                    onChange={event => {
                      if (event.target.files?.[0]) setEstimate(event.target.files[0]);
                    }} />
                  <div className="attachment-box">
                    <div className="section-icon"><FileText size={18} aria-hidden="true" /></div>
                    <div className="min-w-0 flex-1">
                      <p className="break-all text-sm font-semibold">{estimate?.name ?? "Add supporting estimate"}</p>
                      <p className="text-xs text-muted-foreground">{estimate ? "Ready for analysis" : "TXT or text-based PDF · Up to 5 MB"}</p>
                    </div>
                    {estimate ? <Button type="button" variant="ghost" size="icon" aria-label="Remove estimate" onClick={() => attach(null)}>
                      <X />
                    </Button> : <Button type="button" variant="outline" size="sm" onClick={() => fileInput.current?.click()}>
                      <Upload /> Choose file
                    </Button>}
                  </div>
                </div>

                <div className="submit-actions">
                  <Button type="submit" size="lg">
                    {pending === "coverage" ? <LoaderCircle className="animate-spin" /> : null}
                    Check coverage {pending !== "coverage" && <ArrowRight />}
                  </Button>
                  <Button className="comparison-button" type="button" variant="ghost" disabled={!claim} onClick={useWindshield}>
                    Use windshield estimate
                  </Button>
                </div>
              </fieldset>
              <div role="status" aria-live="polite" className="feedback">
                {message && <Alert variant={failed ? "destructive" : "default"} className={failed ? "" : "feedback-ok"}>
                  {!failed && (pending ? <LoaderCircle className="animate-spin" /> : <Check />)}
                  <AlertDescription>{message}</AlertDescription>
                </Alert>}
              </div>
            </form>
          </CardContent>
        </Card>
        <div ref={decisionPanel} tabIndex={-1} className="decision-column">
          {result ? <Result result={result} previous={previous} /> : <ResultPlaceholder />}
        </div>
      </div>
    </main>
  </>;
}
