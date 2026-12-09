"use client";

import { useState, type ChangeEvent, type FormEvent } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { CLAIM_IDS, submitClaim, type SubmitResponse } from "@/lib/api";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { X } from "lucide-react";

const FORM_TYPES = "application/json,.json";
const DOC_TYPES = "application/pdf,image/*,text/plain";

function addFiles(current: File[], e: ChangeEvent<HTMLInputElement>): File[] {
  const added = Array.from(e.target.files ?? []);
  // Clear the input so picking the same file again still fires onChange.
  e.target.value = "";
  return [...current, ...added];
}

function FileList({ files, onRemove }: { files: File[]; onRemove: (index: number) => void }) {
  if (files.length === 0) return null;
  return (
    <ul className="mt-3 flex flex-col divide-y divide-neutral-200 rounded-md border border-neutral-200">
      {files.map((file, index) => (
        <li key={`${file.name}-${file.size}-${index}`} className="flex items-center justify-between gap-3 px-3 py-2">
          <span className="truncate text-sm text-neutral-800" title={file.name}>
            {file.name}
          </span>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="size-7 shrink-0 text-neutral-500 hover:text-black"
            onClick={() => onRemove(index)}
            aria-label={`Remove ${file.name}`}
          >
            <X className="size-4" aria-hidden="true" />
          </Button>
        </li>
      ))}
    </ul>
  );
}

export default function Home() {
  const [claimId, setClaimId] = useState("");
  const [claimForm, setClaimForm] = useState<File | null>(null);
  const [claimFormInputKey, setClaimFormInputKey] = useState(0);
  const [images, setImages] = useState<File[]>([]);
  const [documents, setDocuments] = useState<File[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<SubmitResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const canSubmit = claimId.trim() !== "" && claimForm !== null && !submitting;

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!claimForm) return;
    setSubmitting(true);
    setResult(null);
    setError(null);
    try {
      const response = await submitClaim({
        claimId: claimId.trim(),
        claimForm,
        images,
        documents,
      });
      setResult(response);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Submission failed");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-screen w-full max-w-2xl flex-col gap-6 px-4 py-12">
      <header>
        <h1 className="text-2xl font-semibold text-black">Submit a claim</h1>
        <p className="text-sm text-neutral-500">Upload the claim files and send them to the VeriClaim server.</p>
      </header>

      <form onSubmit={onSubmit} className="flex flex-col gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Claim</CardTitle>
            <CardDescription>Identifier and claim form (JSON).</CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            <div className="flex flex-col gap-2">
              <Label htmlFor="claim-id">Claim ID</Label>
              <Select value={claimId} onValueChange={(value) => setClaimId(value ?? "")}>
                <SelectTrigger id="claim-id" className="w-full">
                  <SelectValue placeholder="Select a claim ID" />
                </SelectTrigger>
                <SelectContent>
                  {CLAIM_IDS.map((id) => (
                    <SelectItem key={id} value={id}>
                      {id}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="flex flex-col gap-2">
              <Label htmlFor="claim-form">Claim form</Label>
              <Input
                key={claimFormInputKey}
                id="claim-form"
                type="file"
                accept={FORM_TYPES}
                onChange={(e) => setClaimForm(e.target.files?.[0] ?? null)}
                required
              />
              {claimForm && (
                <FileList
                  files={[claimForm]}
                  onRemove={() => {
                    setClaimForm(null);
                    // Remount the input so its displayed file name is cleared too.
                    setClaimFormInputKey((k) => k + 1);
                  }}
                />
              )}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Accident images</CardTitle>
            <CardDescription>One or more photos of the damage.</CardDescription>
          </CardHeader>
          <CardContent>
            <Input
              id="images"
              type="file"
              accept="image/*"
              multiple
              onChange={(e) => setImages((current) => addFiles(current, e))}
            />
            <FileList
              files={images}
              onRemove={(index) => setImages((current) => current.filter((_, i) => i !== index))}
            />
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Supporting documents</CardTitle>
            <CardDescription>Estimates, reports or other documents.</CardDescription>
          </CardHeader>
          <CardContent>
            <Input
              id="documents"
              type="file"
              accept={DOC_TYPES}
              multiple
              onChange={(e) => setDocuments((current) => addFiles(current, e))}
            />
            <FileList
              files={documents}
              onRemove={(index) => setDocuments((current) => current.filter((_, i) => i !== index))}
            />
          </CardContent>
        </Card>

        <Button type="submit" disabled={!canSubmit} className="bg-black text-white hover:bg-neutral-800">
          {submitting ? "Submitting..." : "Submit claim"}
        </Button>
      </form>

      {error && (
        <Card>
          <CardContent className="flex items-center gap-3 pt-6">
            <Badge variant="destructive">Error</Badge>
            <p className="text-sm text-neutral-700">{error}</p>
          </CardContent>
        </Card>
      )}

      {result && (
        <Card>
          <CardContent className="flex flex-col gap-2 pt-6">
            <div className="flex items-center gap-3">
              <Badge variant="secondary">{result.status}</Badge>
              <span className="text-sm text-neutral-700">Claim {result.claim_id}</span>
            </div>
            {result.message && <p className="text-sm text-neutral-500">{result.message}</p>}
          </CardContent>
        </Card>
      )}
    </main>
  );
}
