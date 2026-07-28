import { CircleDashed, FileCheck2 } from "lucide-react";

import { getNavigationItemById } from "@/app/navigation";

export function CapabilityStatusPage({
  capabilityId,
}: {
  capabilityId: string;
}) {
  const capability = getNavigationItemById(capabilityId);
  const title = capability?.label ?? "能力页面";
  const stage = capability?.futureStage ?? "后续阶段";

  return (
    <main className="gx-capability-status">
      <div className="gx-capability-status__eyebrow">
        <CircleDashed aria-hidden="true" size={17} />
        能力地图
      </div>
      <h1>{title}</h1>
      <span className="gx-status-badge">规划中</span>
      <p>
        该入口已经纳入光序 ERP 的终局信息架构，用于提前验证导航、权限和页面边界；
        当前阶段不会模拟尚未完成的业务写入。
      </p>
      <dl>
        <div>
          <dt>依赖阶段</dt>
          <dd>{stage}</dd>
        </div>
        <div>
          <dt>当前已完成</dt>
          <dd>导航位置、只读状态说明、未来能力边界</dd>
        </div>
        <div>
          <dt>验收证据</dt>
          <dd>
            <FileCheck2 aria-hidden="true" size={15} />
            P0-S02 应用壳回归测试
          </dd>
        </div>
      </dl>
    </main>
  );
}
