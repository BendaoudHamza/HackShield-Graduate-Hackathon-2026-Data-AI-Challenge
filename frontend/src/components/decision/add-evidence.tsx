"use client";

import { startTransition, useActionState, useState } from "react";
import { FilePlus2 } from "lucide-react";

import { addEvidence, type EvidenceState } from "@/app/claims/[id]/letter-actions";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ACCEPT_ATTRIBUTE, checkFiles, formatBytes } from "@/lib/intake";

const INITIAL: EvidenceState = { status: "idle", message: "" };

export function AddEvidence({ claimId, version, readOnly }: { claimId: string; version: number; readOnly: boolean }) {
  const [state, formAction, pending] = useActionState(addEvidence.bind(null, claimId), INITIAL);
  const [files, setFiles] = useState<File[]>([]);
  const problems = checkFiles(files);
  const disabled = readOnly || pending;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <FilePlus2 className="size-5" aria-hidden /> Add evidence
        </CardTitle>
        <CardDescription>
          New files join the sealed record; earlier evidence and decisions stay available by version. Only the new files
          are extracted, then coverage, history, risk and arbitration are evaluated again.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const data = new FormData();
            data.append("expected_version", String(version));
            for (const f of files) data.append("files", f, f.name);
            startTransition(() => formAction(data));
          }}
          className="space-y-3"
        >
          <Input
            type="file"
            multiple
            accept={ACCEPT_ATTRIBUTE}
            disabled={disabled}
            aria-label="Additional files"
            onChange={(e) => setFiles([...(e.currentTarget.files ?? [])])}
          />
          {files.length > 0 && (
            <ul className="text-xs text-muted-foreground">
              {files.map((f) => (
                <li key={`${f.name}-${f.size}`}>
                  {f.name} · {formatBytes(f.size)}
                </li>
              ))}
            </ul>
          )}
          {problems.length > 0 && (
            <ul className="text-xs text-destructive">{problems.map((p) => <li key={p}>{p}</li>)}</ul>
          )}
          {state.status === "error" && (
            <p role="alert" className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">
              {state.message}
            </p>
          )}
          {readOnly && <p className="text-sm text-muted-foreground">Mock mode is read-only.</p>}
          <Button type="submit" size="sm" disabled={disabled || files.length === 0 || problems.length > 0}>
            {pending ? "Uploading…" : `Add and reprocess (from v${version})`}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
