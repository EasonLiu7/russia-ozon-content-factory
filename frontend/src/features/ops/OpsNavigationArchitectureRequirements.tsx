import {
  ArrowRight,
  BarChart3,
  Bot,
  Boxes,
  CheckCircle2,
  LayoutDashboard,
  Settings,
  ShieldCheck,
  Store,
  Truck,
  type LucideIcon,
} from "lucide-react";

import { OFFICIAL_WEBSITE_ENTRIES } from "../../app/officialWebsiteEntryProjection";
import {
  NAVIGATION_AREAS,
  type OperationalNavigationAreaId,
} from "../../app/navigationPresentation";
import { OpsOfficialWebsiteEntryReference } from "./OpsOfficialWebsiteEntryReference";

type SixDomain = {
  areaId: OperationalNavigationAreaId;
  deliverable: string;
  typicalTasks: readonly string[];
  icon: LucideIcon;
  label: string;
  purpose: string;
};

const SIX_DOMAINS: readonly SixDomain[] = [
  {
    areaId: "home",
    label: "首页",
    icon: LayoutDashboard,
    purpose: "先回答今天要处理什么、哪里异常、经营是否偏离目标，再进入具体业务对象。",
    typicalTasks: ["经营总览", "今日待办", "审批与异常", "最近工作与快捷继续"],
    deliverable: "一个按账号权限聚合、可下钻且不制造假指标的工作入口。",
  },
  {
    areaId: "products",
    label: "产品",
    icon: Boxes,
    purpose: "把市场机会、货源事实、候选商品和标准商品组织为一条可追溯商品资产链。",
    typicalTasks: ["选品项目与结果", "采集与来源商品", "候选商品", "标准商品与发布准备"],
    deliverable: "同一商品身份贯穿发现、认领、编辑、版本和下游交接。",
  },
  {
    areaId: "operations",
    label: "运营",
    icon: Store,
    purpose: "面向平台、店铺与在线商品处理刊登、销售、价格、活动、订单和客户协同。",
    typicalTasks: ["刊登与在线商品", "店铺经营", "价格与促销", "订单与客户服务"],
    deliverable: "运营人员围绕店铺结果工作，不再按后台技术模块寻找功能。",
  },
  {
    areaId: "fulfillment",
    label: "履约",
    icon: Truck,
    purpose: "连接采购、供应商、库存、仓储、物流、退换货和履约异常。",
    typicalTasks: ["采购与供应商", "库存与仓储", "物流与配送", "退换货与履约异常"],
    deliverable: "订单承诺、库存占用和真实履约状态能够一致追踪与恢复。",
  },
  {
    areaId: "ai-workbench",
    label: "AI工作台",
    icon: Bot,
    purpose: "集中承载内容、图片、自动化建议、任务编排和需要人工接管的智能作业。",
    typicalTasks: ["AI 内容", "AI 图片", "自动化建议", "任务、审批与异常队列"],
    deliverable: "每次智能处理都有输入版本、费用、产物、人工修订和失败恢复。",
  },
  {
    areaId: "data",
    label: "数据",
    icon: BarChart3,
    purpose: "统一经营分析、财务结算、成本利润、用量和可追溯的数据口径。",
    typicalTasks: ["经营分析", "财务与结算", "成本与利润", "资源用量与数据质量"],
    deliverable: "所有指标可以追溯范围、周期、来源和计算版本。",
  },
] as const;

const PRIMARY_ENTRIES_BY_AREA = new Map(
  NAVIGATION_AREAS.map((area) => [
    area.id,
    OFFICIAL_WEBSITE_ENTRIES.filter(
      (entry) =>
        entry.areaId === area.id && entry.navigationTier === "PRIMARY",
    ),
  ] as const),
);

const MANAGEMENT_GROUPS = Array.from(
  OFFICIAL_WEBSITE_ENTRIES.filter(({ areaId }) => areaId === "management").reduce(
    (groups, entry) => {
      const entries = groups.get(entry.professionalGroupLabel) ?? [];
      entries.push(entry);
      groups.set(entry.professionalGroupLabel, entries);
      return groups;
    },
    new Map<string, Array<(typeof OFFICIAL_WEBSITE_ENTRIES)[number]>>(),
  ),
  ([label, entries]) => ({ label, entries }),
);

const LEGACY_MAPPING = [
  ["工作台", "首页", "整体迁移", "总览、待办、审批和最近工作收敛到首页。"],
  ["选品与货源", "产品", "整体迁移", "选品、采集、来源和候选交接沿商品链展示。"],
  ["商品与内容", "产品 / AI工作台", "按职责拆分", "商品主数据归产品；内容和图片生产归 AI工作台。"],
  ["刊登与店铺", "运营", "整体迁移", "发布准备、在线商品和店铺经营保持上下游关系。"],
  ["订单与客服", "运营 / 履约", "按状态拆分", "交易与客服归运营；库存、物流和退换履约归履约。"],
  ["采购与履约", "履约", "整体迁移", "采购、供应商、库存、仓储和物流形成统一履约域。"],
  ["自动化", "AI工作台", "整体迁移", "建议、编排、审批和异常接管集中展示。"],
  ["数据与财务", "数据", "整体迁移", "经营指标、成本利润、财务结算和资源用量共享口径。"],
  ["系统与生态", "账户与组织管理", "移出业务六域", "24 个账号、组织、资源和系统入口进入独立管理网关。"],
] as const;

const ADVANCED_TOOLS = NAVIGATION_AREAS.map((area) => ({
  areaId: area.id,
  label: area.label,
  entries: OFFICIAL_WEBSITE_ENTRIES.filter(
    (entry) => entry.areaId === area.id && entry.navigationTier === "ADVANCED",
  ),
})).filter(({ entries }) => entries.length > 0);

const DELIVERY_REQUIREMENTS = [
  "六域、进阶工具、管理入口和规划状态必须由同一结构化导航真源生成，禁止页面各自维护第二份入口表。",
  "稳定能力 ID 与业务对象身份不因改名改变；旧链接必须保留查询参数、实体参数和页面锚点后重定向到新入口。",
  "导航隐藏只改善体验，真实查看、编辑、批量、导出和管理权限必须由后端按组织、业务空间和数据范围强制校验。",
  "规划入口继续提供只读需求、依赖和完成标准，不请求业务 API、不展示可写按钮，也不以示例数据冒充实现。",
  "桌面、平板和手机均能到达全部入口；折叠、横向滚动、键盘焦点和当前入口状态必须可见。",
  "上线验收必须覆盖旧入口刷新、新入口导航、无权限直达、角色变更后重新登录、规划页零写入和核心端到端路径。",
] as const;

export function OpsNavigationArchitectureRequirements() {
  return (
    <section
      className="gx-ops-requirements__section gx-ops-navigation-architecture"
      data-testid="ops-navigation-architecture"
      id="navigation-architecture"
    >
      <div className="gx-ops-requirements__section-heading">
        <Settings aria-hidden="true" />
        <div>
          <span>P1-S02-T12 · 官网信息架构</span>
          <h2>六个业务域、管理网关与权限边界</h2>
        </div>
      </div>
      <p className="gx-ops-requirements__section-intro">
        新官网以六个用户任务域组织业务入口，不删除既有稳定能力 ID。主流程入口保持直接可见，进阶工具默认折叠，账号、组织和系统配置统一进入“账户与组织管理”。
      </p>

      <div className="gx-ops-navigation-architecture__flow" aria-label="新官网导航分层">
        <strong>六个业务域</strong><ArrowRight aria-hidden="true" /><span>主流程入口直接可见</span>
        <ArrowRight aria-hidden="true" /><span>进阶工具按需展开</span>
        <ArrowRight aria-hidden="true" /><span>账户与组织管理独立承载 24 个管理入口</span>
      </div>
      <p className="gx-ops-requirements__section-intro">
        长页面统一使用“页内吸顶锚点导航（滚动定位）”：页面下滑后目录固定在顶部，并随当前阅读章节自动切换高亮；短页面和单任务表单不强制使用，避免制造第二套导航。
      </p>

      <div className="gx-ops-navigation-architecture__domains" data-testid="ops-six-domain-map">
        {SIX_DOMAINS.map(({ areaId, deliverable, icon: Icon, label, purpose, typicalTasks }) => {
          const primaryEntries = PRIMARY_ENTRIES_BY_AREA.get(areaId) ?? [];
          return (
          <article key={label}>
            <div className="gx-ops-navigation-architecture__domain-title">
              <Icon aria-hidden="true" /><h3>{label}</h3>
            </div>
            <p>{purpose}</p>
            <strong>典型任务</strong>
            <ul>{typicalTasks.map((task) => <li key={task}>{task}</li>)}</ul>
            <details
              className="gx-ops-navigation-architecture__primary-entries"
              data-primary-domain-group={areaId}
            >
              <summary>查看官网实际入口（{primaryEntries.length} 个）</summary>
              <div>
                {primaryEntries.map((entry) => (
                  <div
                    data-capability-id={entry.capabilityId}
                    data-primary-entry
                    key={entry.capabilityId}
                  >
                    <OpsOfficialWebsiteEntryReference capabilityId={entry.capabilityId} />
                  </div>
                ))}
              </div>
            </details>
            <footer><b>最终交付</b><span>{deliverable}</span></footer>
          </article>
          );
        })}
      </div>

      <details className="gx-ops-navigation-architecture__advanced">
        <summary>展开进阶工具分层与入口边界</summary>
        <p>进阶工具不是隐藏功能，也不是普通用户完成单品任务的强制步骤；它们用于规则配置、批量治理、异常处理和高频专业操作。下列入口直接由官网导航真源派生，入口增删或重新分域时不得在本页另建手工清单。</p>
        <div>
          {ADVANCED_TOOLS.map(({ areaId, entries, label }) => (
            <article data-advanced-domain-group={areaId} key={areaId}>
              <h3>{label}进阶工具（{entries.length} 个入口）</h3>
              {entries.map((entry) => (
                <div
                  data-advanced-domain={areaId}
                  data-advanced-entry
                  data-capability-id={entry.capabilityId}
                  key={entry.capabilityId}
                >
                  <OpsOfficialWebsiteEntryReference capabilityId={entry.capabilityId} />
                </div>
              ))}
            </article>
          ))}
        </div>
      </details>

      <div className="gx-ops-navigation-architecture__subheading">
        <Settings aria-hidden="true" /><div><span>管理网关</span><h3>24 个管理入口移入账户与组织管理</h3></div>
      </div>
      <p className="gx-ops-requirements__section-intro">
        这些入口严格对应既有能力目录 system-ecosystem-140～144、146～164，不含继续归 AI工作台的“审批规则”（145）。它们不参与六域业务切换；用户从全局账号入口进入，并始终看到当前账号、组织和业务空间上下文。个人资料、账号安全、通知偏好属于当前账号快捷入口，不计入这 24 项迁移能力。
      </p>
      <div className="gx-ops-navigation-architecture__management" data-testid="ops-management-entry-map">
        {MANAGEMENT_GROUPS.map((group) => (
          <article key={group.label}>
            <h3>{group.label}<span>{group.entries.length} 个入口</span></h3>
            <ol>
              {group.entries.map((entry) => (
                <li data-management-entry data-capability-id={entry.capabilityId} key={entry.capabilityId}>
                  <OpsOfficialWebsiteEntryReference capabilityId={entry.capabilityId} />
                </li>
              ))}
            </ol>
          </article>
        ))}
      </div>

      <div className="gx-ops-navigation-architecture__subheading">
        <ShieldCheck aria-hidden="true" /><div><span>权限目标</span><h3>主账号、子账号与自定义角色</h3></div>
      </div>
      <div className="gx-ops-navigation-architecture__warning">
        <strong>目标权限模型不等于当前实现</strong>
        <p>当前后端仍使用六个固定组织角色：主账号、管理员、运营、审核、发布、只读；尚无可持久化、可版本化的自定义角色与独立数据范围模型。目标态的权限以可自定义能力与数据范围为真源，岗位名称只作为可编辑预设。</p>
      </div>
      <div className="gx-ops-requirements__matrix-wrap">
        <table className="gx-ops-requirements__matrix">
          <thead><tr><th>账号类型</th><th>一级入口</th><th>二级能力与控制</th><th>最终开发结果</th></tr></thead>
          <tbody>
            <tr><th scope="row">主账号</th><td>账户与组织管理</td><td>管理组织、成员、角色、数据范围、订阅和资源；禁止删除最后一个有效主账号或把自己锁出组织。</td><td>拥有可审计的组织最高权限，但高风险动作仍需二次确认和后端校验。</td></tr>
            <tr><th scope="row">子账号</th><td>六个业务域结构对所有账号保持固定；权限只改变二级入口的可用、只读、无权限或上下文状态，不按岗位生成不同导航。</td><td>有效权限由角色能力与组织、业务空间、市场、店铺、仓库等数据范围共同计算；撤权后异步任务和下载也必须失效。</td><td>导航、直接路由和 API 返回保持一致，不能通过输入地址越权。</td></tr>
            <tr><th scope="row">自定义角色</th><td>账户与组织管理 → 角色与权限</td><td>创建、复制、编辑、版本比较、成员分配、归档、有效权限预览；预设按岗位提供但允许复制后完整修改，岗位名称不参与授权计算。</td><td>形成持久化角色、能力关系、数据范围、乐观锁、审计和安全迁移，不以浏览器状态代替权限。</td></tr>
          </tbody>
        </table>
      </div>

      <div className="gx-ops-navigation-architecture__subheading">
        <LayoutDashboard aria-hidden="true" /><div><span>兼容迁移</span><h3>旧九个顶部容器到新六域的唯一映射</h3></div>
      </div>
      <div className="gx-ops-requirements__matrix-wrap" data-testid="ops-nine-to-six-mapping">
        <table className="gx-ops-requirements__matrix gx-ops-requirements__matrix--wide">
          <thead><tr><th>旧顶部容器</th><th>新入口</th><th>迁移方式</th><th>开发要求</th></tr></thead>
          <tbody>
            {LEGACY_MAPPING.map(([legacy, target, mode, requirement]) => (
              <tr key={legacy}><th scope="row">{legacy}</th><td>{target}</td><td>{mode}</td><td>{requirement}</td></tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="gx-ops-navigation-architecture__status">
        <article><span>已实现</span><h3>真实入口</h3><p>页面、API、持久化、权限、异常恢复和端到端验收全部成立。</p></article>
        <article><span>部分实现</span><h3>边界公开</h3><p>入口可达，但必须逐项说明当前底座、缺口和不可执行动作。</p></article>
        <article><span>规划中</span><h3>规划入口继续可见</h3><p>进入只读需求页，展示业务定位、依赖和完成标准，不发起业务写入。</p></article>
        <article><span>上下文入口</span><h3>从对象进入</h3><p>商品规格、实体审计等能力只从具体对象进入，不在侧栏制造无上下文链接。</p></article>
      </div>

      <div className="gx-ops-navigation-architecture__delivery">
        <h3>最终必须交付的工程结果</h3>
        <ol>
          {DELIVERY_REQUIREMENTS.map((requirement) => (
            <li key={requirement}><CheckCircle2 aria-hidden="true" /><span>{requirement}</span></li>
          ))}
        </ol>
      </div>
    </section>
  );
}
