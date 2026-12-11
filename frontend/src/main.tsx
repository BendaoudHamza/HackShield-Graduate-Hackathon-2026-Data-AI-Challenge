import { useEffect, useRef, useState, type FormEvent } from "react";
import { createRoot } from "react-dom/client";
import { analyzeClaim, getSampleEstimate, getSamples, type Claim, type Decision } from "./api/claims";
import { Result } from "./components/Result";
import "./styles.css";

function App() {
  const [samples, setSamples] = useState<Claim[]>([]);
  const [selected, setSelected] = useState("");
  const [claim, setClaim] = useState("");
  const [estimate, setEstimate] = useState<File | null>(null);
  const [result, setResult] = useState<Decision | null>(null);
  const [previous, setPrevious] = useState<Decision | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    getSamples().then(items => {
      setSamples(items);
      setSelected(items[0]?.claim_id ?? "");
    }).catch(() => setMessage("Sample claims are unavailable. You can still enter a claim and submit it."));
  }, []);

  async function fillSample() {
    const sample = samples.find(item => item.claim_id === selected);
    if (!sample) return;
    setBusy(true);
    setMessage("Loading sample…");
    try {
      const file = sample.claim_id.endsWith("002") ? null : await getSampleEstimate("standard");
      setClaim(JSON.stringify(sample, null, 2));
      setEstimate(file);
      if (fileInput.current) fileInput.current.value = "";
      setMessage("Sample loaded.");
    } catch (error) {
      setMessage(String(error instanceof Error ? error.message : error));
    } finally {
      setBusy(false);
    }
  }

  async function useWindshield() {
    setBusy(true);
    try {
      setEstimate(await getSampleEstimate("windshield"));
      if (fileInput.current) fileInput.current.value = "";
      setMessage("Windshield estimate attached. Select Check coverage to compare.");
    } catch (error) {
      setMessage(String(error instanceof Error ? error.message : error));
    } finally {
      setBusy(false);
    }
  }

  async function check(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setMessage("Checking coverage…");
    try {
      const parsed = JSON.parse(claim) as Claim;
      const next = await analyzeClaim(parsed, estimate);
      setPrevious(result?.claim_id === next.claim_id ? result : null);
      setResult(next);
      setMessage("Coverage check complete.");
    } catch (error) {
      setMessage(error instanceof SyntaxError ? "The claim must be valid JSON." :
        `${error instanceof Error ? error.message : error} You can retry using Check coverage.`);
    } finally {
      setBusy(false);
    }
  }

  return <>
    <header><b className="mark">V</b> VeriClaim <span>CW9</span></header>
    <main>
      <h1>Is my claim covered?</h1>
      <p className="intro">Check a synthetic auto claim against its policy and repair estimate.</p>
      <form className="card" onSubmit={check}>
        <fieldset disabled={busy}>
          <label htmlFor="sample">Sample claim</label>
          <div className="actions">
            <select id="sample" value={selected} onChange={event => setSelected(event.target.value)}>
              {samples.map(item => <option key={item.claim_id}>{item.claim_id}</option>)}
            </select>
            <button type="button" className="secondary" disabled={!samples.length} onClick={fillSample}>Load sample claim</button>
          </div>
          <label htmlFor="claim">Claim form (JSON)</label>
          <textarea id="claim" required rows={11} value={claim} onChange={event => setClaim(event.target.value)} />
          <label htmlFor="estimate">Repair estimate (optional TXT or PDF)</label>
          <input id="estimate" ref={fileInput} type="file" accept=".txt,.pdf" onChange={event => setEstimate(event.target.files?.[0] ?? null)} />
          {estimate && <p className="muted">Attached: {estimate.name} <button className="text-button" type="button" onClick={() => {
            setEstimate(null);
            if (fileInput.current) fileInput.current.value = "";
          }}>Remove</button></p>}
          <div className="actions">
            <button type="submit">Check coverage</button>
            <button type="button" className="secondary" disabled={!claim} onClick={useWindshield}>Use windshield estimate</button>
          </div>
        </fieldset>
        <p role="status">{message}</p>
      </form>
      {result && <Result result={result} previous={previous} />}
    </main>
  </>;
}

createRoot(document.getElementById("root")!).render(<App />);
