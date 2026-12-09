import { IntakeForm } from "@/components/intake/intake-form";
import { dataMode } from "@/lib/api";

export default function IntakePage() {
  return (
    <div className="space-y-6">
      <section className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight">New claim</h1>
        <p className="text-sm text-muted-foreground">
          Declare an auto incident and attach its evidence. Processing starts as soon as the claim is submitted.
        </p>
      </section>
      <IntakeForm readOnly={dataMode() === "mock"} today={new Date().toISOString().slice(0, 10)} />
    </div>
  );
}
