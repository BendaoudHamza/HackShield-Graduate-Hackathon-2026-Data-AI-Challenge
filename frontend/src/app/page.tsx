import { Workspace } from "@/components/portal/workspace";
import "./portal.css";
export const dynamic = "force-dynamic";

export default function Home() {
  const demos = ["customer", "investigator", "admin"].flatMap(role => {
    const password = process.env[`DEMO_${role.toUpperCase()}_PASSWORD`];
    return password ? [{ role, username: `demo-${role}`, password }] : [];
  });
  return <Workspace demos={demos} />;
}
