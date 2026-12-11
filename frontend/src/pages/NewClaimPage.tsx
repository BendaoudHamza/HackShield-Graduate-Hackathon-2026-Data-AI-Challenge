import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  Database,
  FilePlus2,
  FileText,
  Image as ImageIcon,
  Loader2,
  ShieldCheck,
  Trash2,
  Upload,
} from "lucide-react";
import { type ChangeEvent, type DragEvent, type FormEvent, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { ApiClientError } from "../api/client";
import { usePolicies, useSubmitClaimRun, useSystemStatus } from "../api/hooks";
import type {
  ClaimSubmissionPayload,
  EarlyExitMode,
  LLMExecutionMode,
  RunExecutionOptions,
} from "../api/types";
import { ErrorState } from "../components/common/ErrorState";
import { LoadingState } from "../components/common/LoadingState";
import { formatBytes, formatEur } from "../utils/format";

const DEFAULT_MAX_UPLOAD_BYTES = 5 * 1024 * 1024;
const DEFAULT_ALLOWED_EXTENSIONS = [".jpeg", ".jpg", ".pdf", ".png", ".svg", ".txt", ".webp"];

const INCIDENT_TYPE_OPTIONS = [
  { value: "", label: "Unspecified" },
  { value: "collision", label: "Collision" },
  { value: "mechanical_failure", label: "Mechanical failure" },
  { value: "theft", label: "Theft" },
  { value: "glass", label: "Glass damage" },
  { value: "other", label: "Other" },
] as const;

interface FileValidationIssue {
  filename: string;
  reason: string;
}

function getFileExtension(filename: string): string {
  const idx = filename.lastIndexOf(".");
  return idx >= 0 ? filename.slice(idx).toLowerCase() : "";
}

function classifyClientFileType(ext: string): "image" | "document" {
  if ([".jpg", ".jpeg", ".png", ".webp", ".svg"].includes(ext)) {
    return "image";
  }
  return "document";
}

function extractValidationDetails(err: ApiClientError): string[] {
  const raw = err.details?.errors;
  if (!Array.isArray(raw)) {
    return [];
  }
  return raw
    .map((item) => {
      if (typeof item !== "object" || item === null) {
        return null;
      }
      const rec = item as Record<string, unknown>;
      const loc = Array.isArray(rec.loc) ? rec.loc.join(".") : "";
      const msg = typeof rec.msg === "string" ? rec.msg : "";
      if (!msg) {
        return null;
      }
      return loc ? `${loc}: ${msg}` : msg;
    })
    .filter((entry): entry is string => entry !== null);
}

export function NewClaimPage() {
  const navigate = useNavigate();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const statusQuery = useSystemStatus();
  const policiesQuery = usePolicies();
  const submitClaim = useSubmitClaimRun();

  const status = statusQuery.data;
  const policies = useMemo(() => policiesQuery.data?.policies ?? [], [policiesQuery.data?.policies]);

  const maxUploadBytes = status?.max_upload_bytes ?? DEFAULT_MAX_UPLOAD_BYTES;
  const allowedExtensions = useMemo(
    () => status?.allowed_upload_extensions ?? DEFAULT_ALLOWED_EXTENSIONS,
    [status?.allowed_upload_extensions],
  );
  const allowedExtensionSet = useMemo(
    () => new Set(allowedExtensions.map((ext) => ext.toLowerCase())),
    [allowedExtensions],
  );

  // Claim form state
  const [claimId, setClaimId] = useState("");
  const [selectedPolicyId, setSelectedPolicyId] = useState<string>("");
  const [incidentDate, setIncidentDate] = useState("2026-11-17");
  const [incidentType, setIncidentType] = useState("collision");
  const [location, setLocation] = useState("");
  const [description, setDescription] = useState("");
  const [declaredAmount, setDeclaredAmount] = useState("");
  const [reportedBy, setReportedBy] = useState("policyholder");

  // Attachment state
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [isDragging, setIsDragging] = useState(false);

  // Execution options — preserve safe backend defaults
  const [llmMode, setLlmMode] = useState<LLMExecutionMode>("deterministic");
  const [earlyExitMode, setEarlyExitMode] = useState<EarlyExitMode>("shadow");
  const [shadowEvidenceAgent, setShadowEvidenceAgent] = useState(false);

  // Validation & backend submission errors
  const [clientErrors, setClientErrors] = useState<string[]>([]);
  const [submitError, setSubmitError] = useState<ApiClientError | null>(null);
  const [unexpectedError, setUnexpectedError] = useState<string | null>(null);

  const resolvedPolicyId =
    selectedPolicyId && policies.some((p) => p.policy_id === selectedPolicyId)
      ? selectedPolicyId
      : (policies[0]?.policy_id ?? "");

  const selectedCatalogPolicy = useMemo(
    () => policies.find((p) => p.policy_id === resolvedPolicyId) ?? null,
    [policies, resolvedPolicyId],
  );

  const liveLlmAvailable = status?.live_llm_available === true;
  const effectiveLlmMode: LLMExecutionMode = liveLlmAvailable ? llmMode : "deterministic";
  const availableEarlyExitModes: EarlyExitMode[] = status?.available_early_exit_modes ?? [
    "disabled",
    "shadow",
    "enabled",
  ];

  const fileIssues = useMemo<FileValidationIssue[]>(() => {
    const issues: FileValidationIssue[] = [];
    for (const file of selectedFiles) {
      const ext = getFileExtension(file.name);
      if (!ext || !allowedExtensionSet.has(ext)) {
        issues.push({
          filename: file.name,
          reason: `Unsupported extension "${ext || "none"}". Allowed: ${allowedExtensions.join(", ")}.`,
        });
      }
      if (file.size === 0) {
        issues.push({
          filename: file.name,
          reason: "File is empty (0 bytes).",
        });
      } else if (file.size > maxUploadBytes) {
        issues.push({
          filename: file.name,
          reason: `File size (${formatBytes(file.size)}) exceeds the ${formatBytes(maxUploadBytes)} per-file limit.`,
        });
      }
    }
    return issues;
  }, [selectedFiles, allowedExtensionSet, allowedExtensions, maxUploadBytes]);

  const addFiles = (incoming: FileList | File[]) => {
    const list = Array.from(incoming);
    if (list.length === 0) {
      return;
    }
    setSelectedFiles((prev) => {
      const existingKeys = new Set(prev.map((f) => `${f.name}:${f.size}:${f.lastModified}`));
      const next = [...prev];
      for (const file of list) {
        const key = `${file.name}:${file.size}:${file.lastModified}`;
        if (!existingKeys.has(key)) {
          existingKeys.add(key);
          next.push(file);
        }
      }
      return next;
    });
    setClientErrors([]);
    setSubmitError(null);
    setUnexpectedError(null);
  };

  const handleFileInputChange = (event: ChangeEvent<HTMLInputElement>) => {
    if (event.target.files) {
      addFiles(event.target.files);
      event.target.value = "";
    }
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setIsDragging(false);
    if (event.dataTransfer.files) {
      addFiles(event.dataTransfer.files);
    }
  };

  const handleRemoveFile = (index: number) => {
    setSelectedFiles((prev) => prev.filter((_, idx) => idx !== index));
    setClientErrors([]);
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setClientErrors([]);
    setSubmitError(null);
    setUnexpectedError(null);

    const errors: string[] = [];
    if (!resolvedPolicyId || !selectedCatalogPolicy) {
      errors.push("A valid policy from the backend policy catalogue is required.");
    }
    if (!incidentDate.trim()) {
      errors.push("Incident date is required.");
    }
    if (!description.trim()) {
      errors.push("Incident description is required.");
    }
    const parsedAmount = Number(declaredAmount);
    if (declaredAmount.trim() === "" || Number.isNaN(parsedAmount) || parsedAmount < 0) {
      errors.push("Declared amount must be a valid non-negative number.");
    }
    if (selectedFiles.length === 0) {
      errors.push("At least one attachment file (image or document) is required.");
    }
    for (const issue of fileIssues) {
      errors.push(`${issue.filename}: ${issue.reason}`);
    }

    if (errors.length > 0) {
      setClientErrors(errors);
      return;
    }

    const claimPayload: ClaimSubmissionPayload = {
      claim_id: claimId.trim() ? claimId.trim() : null,
      policy_id: resolvedPolicyId,
      incident_date: incidentDate.trim(),
      incident_type: incidentType.trim() ? incidentType.trim() : null,
      location: location.trim() ? location.trim() : null,
      description: description.trim(),
      declared_amount_eur: parsedAmount,
      reported_by: reportedBy.trim() ? reportedBy.trim() : null,
    };

    const optionsPayload: RunExecutionOptions = {
      llm_mode: effectiveLlmMode,
      early_exit_mode: earlyExitMode,
      shadow_evidence_agent: shadowEvidenceAgent,
    };

    try {
      const created = await submitClaim.mutateAsync({
        claim: claimPayload,
        options: optionsPayload,
        files: selectedFiles,
      });
      navigate(`/claims/${encodeURIComponent(created.run_id)}/details`);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setSubmitError(err);
      } else {
        setUnexpectedError("Unexpected error while submitting the claim.");
      }
    }
  };

  const submitErrorDetails = submitError ? extractValidationDetails(submitError) : [];

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="space-y-2">
        <Link
          to="/claims"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-[#1D4ED8] hover:underline"
        >
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          Back to Claims Management
        </Link>

        <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-[#0F2942]">
              New Claim Submission
            </h1>
            <p className="mt-1 text-sm text-[#64748B]">
              Submit a claim dossier and supporting attachments to{" "}
              <code className="font-mono-code text-xs">POST /api/runs/submit</code> for
              asynchronous multimodal pipeline processing.
            </p>
          </div>
          <div className="inline-flex items-center gap-1.5 rounded-md border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-xs text-amber-900">
            <Database className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span>In-memory session storage (cleared on API restart)</span>
          </div>
        </div>
      </div>

      {/* Capability / Backend readiness loading or error */}
      {statusQuery.isLoading || policiesQuery.isLoading ? (
        <LoadingState label="Loading backend upload limits and policy catalogue..." />
      ) : statusQuery.isError ? (
        <ErrorState
          title="Unable to query backend capabilities"
          error={statusQuery.error}
          onRetry={() => {
            void statusQuery.refetch();
            void policiesQuery.refetch();
          }}
        />
      ) : policiesQuery.isError ? (
        <ErrorState
          title="Unable to load backend policy catalogue"
          error={policiesQuery.error}
          onRetry={() => void policiesQuery.refetch()}
        />
      ) : null}

      {/* Validation & Backend Error Banner */}
      {clientErrors.length > 0 ? (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-950"
        >
          <div className="flex items-start gap-2.5">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-700" aria-hidden="true" />
            <div>
              <p className="font-semibold">Please fix the following before submitting:</p>
              <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs text-rose-900">
                {clientErrors.map((msg) => (
                  <li key={msg}>{msg}</li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      ) : null}

      {submitError ? (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-950"
        >
          <div className="flex items-start gap-2.5">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-700" aria-hidden="true" />
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <p className="font-semibold">Claim submission rejected by API</p>
                <span className="font-mono-code rounded bg-rose-100 px-1.5 py-0.5 text-xs text-rose-800">
                  {submitError.errorCode}
                </span>
                {submitError.status > 0 ? (
                  <span className="font-mono-code text-xs text-rose-800">
                    HTTP {submitError.status}
                  </span>
                ) : null}
              </div>
              <p className="text-xs text-rose-900">{submitError.message}</p>
              {submitError.sourceRef ? (
                <p className="font-mono-code text-xs text-rose-800">
                  Source: {submitError.sourceRef}
                </p>
              ) : null}
              {submitErrorDetails.length > 0 ? (
                <ul className="mt-1 list-disc space-y-0.5 pl-4 font-mono-code text-xs text-rose-900">
                  {submitErrorDetails.map((detail) => (
                    <li key={detail}>{detail}</li>
                  ))}
                </ul>
              ) : null}
            </div>
          </div>
        </div>
      ) : null}

      {unexpectedError ? (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-900"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-700" aria-hidden="true" />
          <span>{unexpectedError}</span>
        </div>
      ) : null}

      <form onSubmit={(e) => void handleSubmit(e)} noValidate className="space-y-6">
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          {/* Left 2 columns: Claim Details + Attachments */}
          <div className="space-y-6 lg:col-span-2">
            {/* Section 1: Claim & Policy Information */}
            <section className="vc-surface p-5 space-y-4">
              <div className="flex items-center gap-2 border-b border-[#E2E8F0] pb-3">
                <FilePlus2 className="h-4 w-4 text-[#0F2942]" aria-hidden="true" />
                <div>
                  <h2 className="text-sm font-semibold text-[#0F2942]">
                    1. Claim &amp; Policy Details
                  </h2>
                  <p className="text-xs text-[#64748B]">
                    Structured fields mapped directly to{" "}
                    <code className="font-mono-code">ClaimSubmissionPayload</code>.
                  </p>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label
                    htmlFor="claim-id"
                    className="block text-xs font-medium text-[#475569]"
                  >
                    Claim ID <span className="text-[#64748B]">(optional)</span>
                  </label>
                  <input
                    id="claim-id"
                    type="text"
                    value={claimId}
                    onChange={(e) => setClaimId(e.target.value)}
                    placeholder="Auto-generated if left blank (CLM-WEB-...)"
                    className="font-mono-code mt-1 w-full rounded-md border border-[#CBD5E1] bg-white px-3 py-2 text-sm text-[#0F172A] placeholder:font-sans placeholder:text-slate-400"
                  />
                </div>

                <div>
                  <label
                    htmlFor="policy-select"
                    className="block text-xs font-medium text-[#475569]"
                  >
                    Policy ID (Catalogue) <span className="text-rose-700">*</span>
                  </label>
                  <select
                    id="policy-select"
                    value={resolvedPolicyId}
                    disabled={policies.length === 0}
                    onChange={(e) => setSelectedPolicyId(e.target.value)}
                    className="font-mono-code mt-1 w-full rounded-md border border-[#CBD5E1] bg-white px-3 py-2 text-sm text-[#0F172A] disabled:bg-slate-100 disabled:text-slate-500"
                  >
                    {policies.length === 0 ? (
                      <option value="">No catalogue policies loaded</option>
                    ) : (
                      policies.map((pol) => (
                        <option key={pol.policy_id} value={pol.policy_id}>
                          {pol.policy_id} ({pol.product ?? "auto"} · {formatEur(pol.deductible_eur)}{" "}
                          deductible)
                        </option>
                      ))
                    )}
                  </select>
                </div>

                {selectedCatalogPolicy ? (
                  <div className="sm:col-span-2 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3.5 py-2.5 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono-code font-semibold text-[#0F2942]">
                        {selectedCatalogPolicy.policy_id}
                      </span>
                      <span className="vc-tabular text-[#475569]">
                        Effective: {selectedCatalogPolicy.effective_from ?? "?"} →{" "}
                        {selectedCatalogPolicy.effective_to ?? "?"} · Deductible:{" "}
                        <strong>{formatEur(selectedCatalogPolicy.deductible_eur)}</strong>
                      </span>
                    </div>
                    <div className="mt-1.5 flex flex-wrap gap-1.5">
                      {selectedCatalogPolicy.declared_coverages.map((cov) => (
                        <span
                          key={cov.raw_name}
                          className={`font-mono-code rounded border px-1.5 py-0.5 text-[11px] ${
                            cov.has_grounded_contractual_rule
                              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                              : "border-amber-200 bg-amber-50 text-amber-900"
                          }`}
                        >
                          {cov.canonical_name}
                        </span>
                      ))}
                    </div>
                  </div>
                ) : null}

                <div>
                  <label
                    htmlFor="incident-date"
                    className="block text-xs font-medium text-[#475569]"
                  >
                    Incident Date <span className="text-rose-700">*</span>
                  </label>
                  <input
                    id="incident-date"
                    type="date"
                    required
                    value={incidentDate}
                    onChange={(e) => setIncidentDate(e.target.value)}
                    className="vc-tabular mt-1 w-full rounded-md border border-[#CBD5E1] bg-white px-3 py-2 text-sm text-[#0F172A]"
                  />
                </div>

                <div>
                  <label
                    htmlFor="incident-type"
                    className="block text-xs font-medium text-[#475569]"
                  >
                    Incident Type
                  </label>
                  <select
                    id="incident-type"
                    value={incidentType}
                    onChange={(e) => setIncidentType(e.target.value)}
                    className="mt-1 w-full rounded-md border border-[#CBD5E1] bg-white px-3 py-2 text-sm text-[#0F172A]"
                  >
                    {INCIDENT_TYPE_OPTIONS.map((opt) => (
                      <option key={opt.value || "empty"} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label
                    htmlFor="declared-amount"
                    className="block text-xs font-medium text-[#475569]"
                  >
                    Declared Amount (EUR) <span className="text-rose-700">*</span>
                  </label>
                  <input
                    id="declared-amount"
                    type="number"
                    min="0"
                    step="0.01"
                    required
                    value={declaredAmount}
                    onChange={(e) => setDeclaredAmount(e.target.value)}
                    placeholder="e.g. 1850.00"
                    className="vc-tabular mt-1 w-full rounded-md border border-[#CBD5E1] bg-white px-3 py-2 text-sm text-[#0F172A]"
                  />
                </div>

                <div>
                  <label
                    htmlFor="incident-location"
                    className="block text-xs font-medium text-[#475569]"
                  >
                    Incident Location
                  </label>
                  <input
                    id="incident-location"
                    type="text"
                    value={location}
                    onChange={(e) => setLocation(e.target.value)}
                    placeholder="e.g. Lyon, Parking Bellecour"
                    className="mt-1 w-full rounded-md border border-[#CBD5E1] bg-white px-3 py-2 text-sm text-[#0F172A]"
                  />
                </div>

                <div className="sm:col-span-2">
                  <label
                    htmlFor="reported-by"
                    className="block text-xs font-medium text-[#475569]"
                  >
                    Reported By
                  </label>
                  <input
                    id="reported-by"
                    type="text"
                    value={reportedBy}
                    onChange={(e) => setReportedBy(e.target.value)}
                    placeholder="policyholder"
                    className="mt-1 w-full rounded-md border border-[#CBD5E1] bg-white px-3 py-2 text-sm text-[#0F172A]"
                  />
                </div>

                <div className="sm:col-span-2">
                  <label
                    htmlFor="incident-description"
                    className="block text-xs font-medium text-[#475569]"
                  >
                    Incident Description <span className="text-rose-700">*</span>
                  </label>
                  <textarea
                    id="incident-description"
                    required
                    rows={4}
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                    placeholder="Describe the incident circumstances, impacted vehicle zone, and observed damage..."
                    className="mt-1 w-full rounded-md border border-[#CBD5E1] bg-white px-3 py-2 text-sm text-[#0F172A]"
                  />
                </div>
              </div>
            </section>

            {/* Section 2: Attachments Upload */}
            <section className="vc-surface p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] pb-3">
                <div className="flex items-center gap-2">
                  <Upload className="h-4 w-4 text-[#0F2942]" aria-hidden="true" />
                  <div>
                    <h2 className="text-sm font-semibold text-[#0F2942]">
                      2. Supporting Attachments <span className="text-rose-700">*</span>
                    </h2>
                    <p className="text-xs text-[#64748B]">
                      Upload one or more damage photos (JPEG, PNG, WEBP, SVG) and/or repair
                      estimates (PDF, TXT).
                    </p>
                  </div>
                </div>
                <span className="font-mono-code rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-0.5 text-[11px] text-[#475569]">
                  Max {formatBytes(maxUploadBytes)} / file
                </span>
              </div>

              <div
                onDragOver={(e) => {
                  e.preventDefault();
                  setIsDragging(true);
                }}
                onDragLeave={() => setIsDragging(false)}
                onDrop={handleDrop}
                className={`rounded-lg border-2 border-dashed p-6 text-center transition-colors ${
                  isDragging
                    ? "border-[#1D4ED8] bg-blue-50/70"
                    : "border-[#CBD5E1] bg-[#F8FAFC] hover:border-[#94A3B8]"
                }`}
              >
                <input
                  ref={fileInputRef}
                  id="claim-attachments"
                  type="file"
                  multiple
                  accept={allowedExtensions.join(",")}
                  onChange={handleFileInputChange}
                  className="sr-only"
                />
                <Upload className="mx-auto h-7 w-7 text-[#64748B]" aria-hidden="true" />
                <p className="mt-2 text-sm font-medium text-[#0F2942]">
                  Drag and drop claim files here, or{" "}
                  <button
                    type="button"
                    onClick={() => fileInputRef.current?.click()}
                    className="text-[#1D4ED8] underline hover:text-[#1E40AF]"
                  >
                    browse files
                  </button>
                </p>
                <p className="font-mono-code mt-1.5 text-[11px] text-[#64748B]">
                  Allowed extensions: {allowedExtensions.join(", ")} · Max per file:{" "}
                  {formatBytes(maxUploadBytes)}
                </p>
              </div>

              {selectedFiles.length > 0 ? (
                <ul className="space-y-2">
                  {selectedFiles.map((file, idx) => {
                    const ext = getFileExtension(file.name);
                    const kind = classifyClientFileType(ext);
                    const issuesForFile = fileIssues.filter((i) => i.filename === file.name);
                    const hasIssue = issuesForFile.length > 0;
                    return (
                      <li
                        key={`${file.name}-${file.size}-${file.lastModified}`}
                        className={`flex items-start justify-between gap-3 rounded-md border px-3.5 py-2.5 text-xs ${
                          hasIssue
                            ? "border-rose-200 bg-rose-50/60"
                            : "border-[#E2E8F0] bg-[#F8FAFC]"
                        }`}
                      >
                        <div className="flex min-w-0 items-start gap-2.5">
                          {kind === "image" ? (
                            <ImageIcon
                              className="mt-0.5 h-4 w-4 shrink-0 text-[#0F2942]"
                              aria-hidden="true"
                            />
                          ) : (
                            <FileText
                              className="mt-0.5 h-4 w-4 shrink-0 text-[#0F2942]"
                              aria-hidden="true"
                            />
                          )}
                          <div className="min-w-0">
                            <p className="font-mono-code truncate font-medium text-[#0F2942]">
                              {file.name}
                            </p>
                            <p className="text-[11px] text-[#64748B]">
                              {kind} ({ext || "no ext"}) · {formatBytes(file.size)}
                            </p>
                            {issuesForFile.map((issue) => (
                              <p key={issue.reason} className="mt-0.5 text-[11px] text-rose-800">
                                {issue.reason}
                              </p>
                            ))}
                          </div>
                        </div>
                        <button
                          type="button"
                          onClick={() => handleRemoveFile(idx)}
                          aria-label={`Remove ${file.name}`}
                          className="rounded p-1 text-[#64748B] hover:bg-slate-200/70 hover:text-rose-700"
                        >
                          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                        </button>
                      </li>
                    );
                  })}
                </ul>
              ) : (
                <p className="text-xs text-[#64748B]">
                  No files selected yet. Backend validation requires at least one non-empty file.
                </p>
              )}
            </section>
          </div>

          {/* Right column: Execution Options & Submit */}
          <div className="space-y-6">
            <section className="vc-surface p-5 space-y-4">
              <div className="flex items-center gap-2 border-b border-[#E2E8F0] pb-3">
                <ShieldCheck className="h-4 w-4 text-[#0F2942]" aria-hidden="true" />
                <div>
                  <h2 className="text-sm font-semibold text-[#0F2942]">
                    3. Execution Options
                  </h2>
                  <p className="text-xs text-[#64748B]">
                    Safe deterministic defaults preserved unless explicitly overridden.
                  </p>
                </div>
              </div>

              {/* LLM Mode */}
              <fieldset className="space-y-2">
                <legend className="text-xs font-semibold uppercase tracking-wide text-[#64748B]">
                  LLM Execution Mode
                </legend>
                <label className="flex cursor-pointer items-start gap-2.5 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3 text-xs">
                  <input
                    type="radio"
                    name="llm_mode"
                    value="deterministic"
                    checked={effectiveLlmMode === "deterministic"}
                    onChange={() => setLlmMode("deterministic")}
                    className="mt-0.5"
                  />
                  <div>
                    <p className="font-semibold text-[#0F2942]">
                      Deterministic (Offline) — Default
                    </p>
                    <p className="mt-0.5 text-[#64748B]">
                      Zero external LLM calls; reproducible evidence analysis and deterministic
                      rules.
                    </p>
                  </div>
                </label>

                <label
                  className={`flex items-start gap-2.5 rounded-md border p-3 text-xs ${
                    liveLlmAvailable
                      ? "cursor-pointer border-[#E2E8F0] bg-[#F8FAFC]"
                      : "cursor-not-allowed border-slate-200 bg-slate-50 opacity-70"
                  }`}
                >
                  <input
                    type="radio"
                    name="llm_mode"
                    value="live"
                    disabled={!liveLlmAvailable}
                    checked={effectiveLlmMode === "live"}
                    onChange={() => setLlmMode("live")}
                    className="mt-0.5"
                  />
                  <div>
                    <p className="font-semibold text-[#0F2942]">
                      Live LLM (Server-Configured Opt-In)
                    </p>
                    {liveLlmAvailable ? (
                      <p className="mt-0.5 text-emerald-800">
                        Available on server (
                        <code className="font-mono-code">
                          {status?.configured_model ?? "configured"}
                        </code>
                        ). Credentials stay strictly server-side.
                      </p>
                    ) : (
                      <p className="mt-0.5 text-[#64748B]">
                        Unavailable: server environment has no live LLM configured. Never activated
                        silently.
                      </p>
                    )}
                  </div>
                </label>
              </fieldset>

              {/* Early Exit Mode */}
              <div>
                <label
                  htmlFor="early-exit-mode"
                  className="block text-xs font-semibold uppercase tracking-wide text-[#64748B]"
                >
                  Early Exit Mode
                </label>
                <select
                  id="early-exit-mode"
                  value={earlyExitMode}
                  onChange={(e) => setEarlyExitMode(e.target.value as EarlyExitMode)}
                  className="mt-1.5 w-full rounded-md border border-[#CBD5E1] bg-white px-3 py-2 text-sm text-[#0F172A]"
                >
                  {availableEarlyExitModes.map((mode) => (
                    <option key={mode} value={mode}>
                      {mode === "shadow"
                        ? "shadow (default — evaluate guards, run full S4–S6)"
                        : mode === "disabled"
                          ? "disabled (skip preliminary gate)"
                          : "enabled (opt-in guarded bypass when all 7 guards pass)"}
                    </option>
                  ))}
                </select>
              </div>

              {/* Shadow Evidence Agent */}
              {status?.shadow_evidence_agent_available !== false ? (
                <label className="flex cursor-pointer items-start gap-2.5 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3 text-xs">
                  <input
                    type="checkbox"
                    checked={shadowEvidenceAgent}
                    onChange={(e) => setShadowEvidenceAgent(e.target.checked)}
                    className="mt-0.5"
                  />
                  <div>
                    <p className="font-semibold text-[#0F2942]">
                      Run experimental Shadow EvidenceAnalysisAgent
                    </p>
                    <p className="mt-0.5 text-[#64748B]">
                      Disabled by default. Isolated diagnostic only — cannot alter EvidenceStore,
                      coverage, fraud, or routing.
                    </p>
                  </div>
                </label>
              ) : null}

              {/* Architectural Boundary Reminder */}
              <div className="rounded-md border border-blue-200 bg-[#EFF6FF] p-3 text-xs text-[#0F2942]">
                <p className="font-semibold">Decision Boundary</p>
                <p className="mt-1 leading-relaxed text-[#334155]">
                  Uploaded images and PDFs produce structured evidence only. Contractual coverage,
                  fraud assessment, and final routing remain strictly backend-computed Python
                  decisions.
                </p>
              </div>

              <button
                type="submit"
                disabled={submitClaim.isPending || fileIssues.length > 0 || !selectedCatalogPolicy}
                className="inline-flex w-full items-center justify-center gap-2 rounded-md bg-[#0F2942] px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-[#163A5C] disabled:cursor-not-allowed disabled:opacity-60"
              >
                {submitClaim.isPending ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                    Submitting claim…
                  </>
                ) : (
                  <>
                    <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                    Submit Claim for Processing
                  </>
                )}
              </button>
            </section>
          </div>
        </div>
      </form>
    </div>
  );
}
