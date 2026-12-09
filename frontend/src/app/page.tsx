import Link from "next/link";
import { ChevronRight } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { dataMode, listClaims } from "@/lib/api";

export default async function HomePage() {
  const claims = await listClaims();
  const mode = dataMode();

  return (
    <div className="space-y-8">
      <section className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight">Claims</h1>
        <p className="text-sm text-muted-foreground">
          Open a claim to inspect the evidence each specialist extracted, with its source and confidence.
        </p>
      </section>

      <Card>
        <CardHeader>
          <CardTitle>Open a claim</CardTitle>
          <CardDescription>Enter a claim ID (letters, digits, hyphen or underscore).</CardDescription>
        </CardHeader>
        <CardContent>
          <form action="/claims" className="flex gap-2">
            <Input name="id" placeholder="CS-PHASE1" required pattern="[A-Za-z0-9_-]{1,128}" aria-label="Claim ID" />
            <Button type="submit">Open</Button>
          </form>
        </CardContent>
      </Card>

      {claims.length > 0 ? (
        <ul className="divide-y rounded-lg border">
          {claims.map((c) => (
            <li key={c.claim_id}>
              <Link
                href={`/claims/${encodeURIComponent(c.claim_id)}`}
                className="flex items-center justify-between px-4 py-3 hover:bg-muted/50"
              >
                <span className="space-y-0.5">
                  <span className="block font-mono text-sm">{c.claim_id}</span>
                  <span className="block text-xs text-muted-foreground">{c.label}</span>
                </span>
                <span className="flex items-center gap-2">
                  <Badge variant="outline">{c.origin}</Badge>
                  <ChevronRight className="size-4 text-muted-foreground" aria-hidden />
                </span>
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        mode === "live" && (
          <p className="text-sm text-muted-foreground">
            The backend does not list claims yet. Open one by ID.
          </p>
        )
      )}
    </div>
  );
}
