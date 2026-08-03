import { officialWebsiteEntryById } from "../../app/officialWebsiteEntryProjection";

type OpsOfficialWebsiteEntryReferenceProps = {
  capabilityId: string;
  samePageSection?: string;
};

export function OpsOfficialWebsiteEntryReference({
  capabilityId,
  samePageSection,
}: OpsOfficialWebsiteEntryReferenceProps) {
  const entry = officialWebsiteEntryById(capabilityId);
  if (!entry) {
    throw new Error(`OPS 引用的能力 ${capabilityId} 不存在于官网能力真源`);
  }

  return (
    <div
      className="gx-ops-official-entry"
      data-capability-id={entry.capabilityId}
      data-entry-layer={entry.entryLayerLabel}
      data-implementation-status={entry.implementationStatus}
    >
      <strong>{`${entry.areaLabel} → ${entry.entryLayerLabel} → ${entry.label}`}</strong>
      <div className="gx-ops-official-entry__identity">
        <code>{entry.capabilityId}</code>
        {entry.routeSuffix ? <code>{entry.routeSuffix}</code> : <em>从具体业务对象进入</em>}
      </div>
      {samePageSection ? <div><small>{`同页功能区：${samePageSection}`}</small></div> : null}
      <div><small>{`${entry.implementationStatusLabel} · ${entry.availabilityLabel}`}</small></div>
    </div>
  );
}
