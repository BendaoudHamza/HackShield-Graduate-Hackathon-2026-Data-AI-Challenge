import { cookies } from "next/headers";
import { redirect } from "next/navigation";
export default async function LegacyWorkspace({
  children,
}: {
  children: React.ReactNode;
}) {
  const token = (await cookies()).get("claimshield_session");
  if (!token) redirect("/");
  const result = await fetch(
    (process.env.BACKEND_URL || "http://127.0.0.1:8000") + "/portal-api/me",
    {
      headers: {
        Cookie: "claimshield_session=" + encodeURIComponent(token.value),
      },
      cache: "no-store",
    },
  );
  if (!result.ok || (await result.json()).role !== "admin") redirect("/");
  return <main className="mx-auto max-w-6xl p-6">{children}</main>;
}
