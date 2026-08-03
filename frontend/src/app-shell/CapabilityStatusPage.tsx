import { CircleDashed } from "lucide-react";
import { Link } from "react-router";

import { CAPABILITY_CATALOG } from "@/app/capabilityCatalog";
import { officialWebsiteEntryById } from "@/app/officialWebsiteEntryProjection";

function StringList({ values }: { values: readonly string[] }) {
  return (
    <ul>
      {values.map((value) => (
        <li key={value}>{value}</li>
      ))}
    </ul>
  );
}

export function CapabilityStatusPage({
  capabilityId,
}: {
  capabilityId: string;
}) {
  const capability = CAPABILITY_CATALOG.find(
    (candidate) => candidate.id === capabilityId,
  );
  const officialEntry = officialWebsiteEntryById(capabilityId);

  if (!capability || !officialEntry || capability.status !== "PLANNED") {
    return (
      <main className="gx-capability-status" role="status">
        <div className="gx-capability-status__eyebrow">
          <CircleDashed aria-hidden="true" size={17} />
          能力地图
        </div>
        <h1>能力未登记或不可作为规划页</h1>
        <strong>只读 · 当前无业务写入</strong>
        <p>
          该地址没有对应的规划能力。真实可用能力应进入其业务页面，上下文能力应从具体实体进入。
        </p>
      </main>
    );
  }

  return (
    <main className="gx-capability-status" role="status">
      <div className="gx-capability-status__eyebrow">
        <CircleDashed aria-hidden="true" size={17} />
        能力地图
      </div>
      <h1>{capability.label}</h1>
      <span className="gx-status-badge">未实现</span>
      <p>
        <strong>只读 · 当前无业务写入</strong>
      </p>
      <dl>
        <div>
          <dt>顶部业务域</dt>
          <dd>{officialEntry.areaLabel}</dd>
        </div>
        <div>
          <dt>入口层级</dt>
          <dd>{officialEntry.entryLayerLabel}</dd>
        </div>
        <div>
          <dt>专业领域</dt>
          <dd>{capability.domainLabel}</dd>
        </div>
        <div>
          <dt>专业分组</dt>
          <dd>{capability.groupLabel}</dd>
        </div>
        <div>
          <dt>入口 ID</dt>
          <dd>{capability.id}</dd>
        </div>
        <div>
          <dt>真实实施状态</dt>
          <dd>未实现 · 当前只有产品定义，不具备业务能力</dd>
        </div>
        <div>
          <dt>业务定位</dt>
          <dd>{capability.positioning}</dd>
        </div>
        <div>
          <dt>推荐职责 / 可编辑角色模板</dt>
          <dd className="gx-capability-status__qualified-fact">
            <p>
              注册账号默认是主账号；以下职责只用于创建角色时的可编辑预设，
              不会生成固定导航，也不替代自定义权限与数据范围。
            </p>
            <StringList values={capability.roles} />
          </dd>
        </div>
        <div>
          <dt>核心业务对象</dt>
          <dd>{capability.primaryBusinessObject}</dd>
        </div>
        <div>
          <dt>全部业务对象</dt>
          <dd>
            <StringList values={capability.businessObjects} />
          </dd>
        </div>
        <div>
          <dt>页面必须具备的结构</dt>
          <dd>
            <StringList values={capability.pageStructure} />
          </dd>
        </div>
        <div>
          <dt>升级为“已实现”的完成标准</dt>
          <dd>
            <StringList values={capability.completionCriteria} />
          </dd>
        </div>
        <div>
          <dt>功能上线后能够完成</dt>
          <dd>
            <StringList values={capability.futureCapabilities} />
          </dd>
        </div>
        <div>
          <dt>上游</dt>
          <dd>
            <StringList values={capability.upstream} />
          </dd>
        </div>
        <div>
          <dt>输出去向 / 业务对象</dt>
          <dd className="gx-capability-status__qualified-fact">
            <p>
              当前能力目录只登记输出去向；具体输出实体、字段和状态将在该能力进入实施规格时冻结。
            </p>
            <StringList values={capability.downstream} />
          </dd>
        </div>
        <div>
          <dt>自动化与人工接管边界</dt>
          <dd>
            当前规划页不会执行任何自动化。未来仅允许具备权限校验、幂等、限流、审计和恢复策略的低风险步骤自动运行；验证码、支付、生产批量写入、不可逆操作和例外处理必须由人工确认或接管。
          </dd>
        </div>
        <div>
          <dt>目标阶段</dt>
          <dd>{capability.targetStage}</dd>
        </div>
        <div>
          <dt>当前已有底座</dt>
          <dd>
            <StringList values={capability.availableFoundation} />
          </dd>
        </div>
        <div>
          <dt>尚未实现的能力</dt>
          <dd>
            <StringList values={capability.missingCapabilities} />
          </dd>
        </div>
        <div>
          <dt>业务示例与帮助</dt>
          <dd>
            <p>
              规划场景示例：
              {capability.futureCapabilities[0] ?? "尚未登记具体场景"}
            </p>
            <Link to="/roadmap">查看产品路线图与帮助</Link>
          </dd>
        </div>
      </dl>
    </main>
  );
}
