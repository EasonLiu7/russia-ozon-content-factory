import { OpsOfficialWebsiteEntryReference } from "./OpsOfficialWebsiteEntryReference";
import { OpsScenarioReferences } from "./OpsRequirementScenarioCatalog";

export type OpsDeliveryContract = {
  id: string;
  page: string;
  samePageSection?: string;
  capability: string;
  object: string;
  api: string;
  states: string;
  permissions: string;
  recovery: string;
  acceptance: string;
  result: string;
};

type OpsDeliveryContractCardsProps = {
  rows: readonly OpsDeliveryContract[];
};

const CONTRACT_FIELDS: readonly {
  key: keyof Pick<
    OpsDeliveryContract,
    "object" | "api" | "states" | "permissions" | "recovery"
  >;
  label: string;
  code?: boolean;
}[] = [
  { key: "object", label: "核心业务对象", code: true },
  { key: "api", label: "接口资源族", code: true },
  { key: "states", label: "关键状态" },
  { key: "permissions", label: "关键权限" },
  { key: "recovery", label: "异常与恢复" },
];

export function OpsDeliveryContractCards({ rows }: OpsDeliveryContractCardsProps) {
  return (
    <div className="gx-ops-delivery-contracts">
      {rows.map((row, index) => (
        <article
          className="gx-ops-delivery-contract"
          data-delivery-contract
          data-capability-id={row.id}
          key={`${row.id}-${row.page}`}
        >
          <header className="gx-ops-delivery-contract__header">
            <span>{String(index + 1).padStart(2, "0")}</span>
            <div>
              <h3>{row.page}</h3>
              <p>{row.capability}</p>
            </div>
          </header>

          <div className="gx-ops-delivery-contract__official-entry">
            <OpsOfficialWebsiteEntryReference
              capabilityId={row.id}
              samePageSection={row.samePageSection}
            />
          </div>

          <dl className="gx-ops-delivery-contract__fields">
            {CONTRACT_FIELDS.map(({ code, key, label }) => (
              <div key={key}>
                <dt>{label}</dt>
                <dd>{code ? <code>{row[key]}</code> : row[key]}</dd>
              </div>
            ))}
            <div>
              <dt>对应验收场景</dt>
              <dd><OpsScenarioReferences spec={row.acceptance} /></dd>
            </div>
          </dl>

          <footer className="gx-ops-delivery-contract__result">
            <strong>完成后的最终结果</strong>
            <p>{row.result}</p>
          </footer>
        </article>
      ))}
    </div>
  );
}
