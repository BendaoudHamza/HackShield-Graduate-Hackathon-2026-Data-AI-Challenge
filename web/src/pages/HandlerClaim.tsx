import { PageHeading } from '../components/common';

export default function HandlerClaim({ claimRef }: { claimRef: string }) {
  return (
    <>
      <PageHeading>HandlerClaim</PageHeading>
      <p className="vc-lead">{claimRef}: this view is built in a later phase.</p>
    </>
  );
}
