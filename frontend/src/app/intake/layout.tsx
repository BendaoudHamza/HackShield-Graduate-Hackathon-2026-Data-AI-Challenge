import StaffWorkspace from "@/components/portal/staff-layout";
export default function IntakeLayout({ children }: {children:React.ReactNode}) {
  return <StaffWorkspace adminOnly>{children}</StaffWorkspace>;
}
