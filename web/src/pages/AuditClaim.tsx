import { PageHeading } from '../components/common';

export default function AuditClaim({ claimRef }: { claimRef: string }) {
  return (
    <>
      <PageHeading>AuditClaim</PageHeading>
      <p className="vc-lead">{claimRef}: this view is built in a later phase.</p>
    </>
  );
}
