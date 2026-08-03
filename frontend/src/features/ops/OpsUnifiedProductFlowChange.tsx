import {
  ArrowRight,
  CheckCircle2,
  CircleDot,
  GitMerge,
  Link2,
  PackageCheck,
  SearchCheck,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import { OpsOfficialWebsiteEntryReference } from "./OpsOfficialWebsiteEntryReference";

type OpsUnifiedProductFlowChangeProps = {
  focus: "discovery" | "production";
};

const linkFlow = [
  ["链接采集", "粘贴一个或多个 1688 商品链接，创建可追踪采集任务并保留来源事实。"],
  ["认领", "核对商品缩略图、来源、规格和重复关系，明确认领为新商品或关联已有商品。"],
  ["智能编辑", "自动识别类目属性，生成目标市场文案和图片，测算价格；全部结果允许人工修订。"],
  ["发布", "选择目标平台与店铺，完成必填、合规、利润和字段预检，再冻结发布版本。"],
];

const selectionFlow = [
  ["选品器", "保存可复用选品项目，按用户选择的预设、条件、权重和门禁运行并生成版本化结果。"],
  ["认领", "从推荐、观察、淘汰结果中选择商品；认领动作幂等创建候选及标准商品草稿。"],
  ["智能编辑", "与链接采集共用同一商品编辑器、类目属性、内容图片、成本定价和人工修订能力。"],
  ["发布", "按平台和店铺生成独立市场版本；当前只开放冻结商品包与零写入预检。"],
];

const changeRows = [
  ["主流程", "原先按七个专业页面顺序跳转", "压缩为采集或选品、认领、智能编辑、发布四步主流程"],
  ["选品入口", "只有能力目录和需求说明", "新增选品项目、运行、结果池、评分证据、保留期限与认领动作"],
  ["链接入口", "采集任务与商品认领入口割裂", "任务或来源商品可携带来源商品与快照上下文直接进入认领"],
  ["认领结果", "认领后停留在来源列表", "成功后直接进入对应标准商品的智能编辑抽屉"],
  ["商品编辑", "多个进阶工具反复打开相似页面", "一个商品上下文内完成事实、平台类目、定价、内容图片和发布准备"],
  ["进阶工具", "容易被误解为必经流水线", "改为规则配置、批量治理、异常队列和高级运营中心"],
  ["发布边界", "预检与真实写入容易混淆", "继续保持零写入预检；真实 Ozon 写入仍未开放"],
];

const deliveryRows = [
  {
    scope:
    "选品项目",
    capabilityId: "market-selection-014",
    section: "选品项目库与选品器",
    delivered: "创建、编辑并复用选品条件；每次运行冻结项目版本",
    status: "已接入当前落库的真实 1688 确认快照；全市场数据源待接入",
  },
  {
    scope:
    "选品结果池",
    capabilityId: "market-selection-014",
    section: "运行、机会信号与商品结果",
    delivered: "展示商品图、来源、价格、评分证据和七天保留期；结果可幂等认领",
    status: "当前数据范围可用；不会用静态样例补足结果",
  },
  {
    scope:
    "链接采集认领",
    capabilityId: "source-hub-016",
    delivered: "已完成快照携带来源商品和快照上下文直达认领；认领后打开对应商品",
    status: "上下文直达已完成；本地采集执行终端仍待接入",
  },
  {
    scope:
    "统一智能编辑",
    capabilityId: "product-hub-032",
    delivered: "在同一商品上下文处理来源事实、平台版本、类目属性、定价、目标市场内容图片和人工修订",
    status: "现有 P1-S02 能力已汇流；URL 可恢复当前商品和作业区域",
  },
  {
    scope:
    "发布准备",
    capabilityId: "listing-online-products-061",
    delivered: "冻结待刊登商品包并执行字段级预检，保留审计与上游过期标记",
    status: "零外部写入可用；真实店铺发布、批量发布与失败恢复待后续接入",
  },
  {
    scope: "进阶工具",
    capabilityId: "product-hub-035",
    delivered: "货源、类目、内容、定价、刊登等入口继续承载规则配置、批量治理、异常队列与高级运营",
    status: "路由保留，业务定位已调整；不再要求单品逐页通关",
  },
] as const;

function FlowLane({ title, summary, steps }: { title: string; summary: string; steps: string[][] }) {
  return (
    <article className="gx-ops-flow-change__lane">
      <header><strong>{title}</strong><span>{summary}</span></header>
      <div className="gx-ops-flow-change__steps">
        {steps.map(([name, detail], index) => (
          <div key={name}>
            <span>{String(index + 1).padStart(2, "0")}</span>
            <h3>{name}</h3>
            <p>{detail}</p>
            {index < steps.length - 1 ? <ArrowRight aria-hidden="true" /> : <PackageCheck aria-hidden="true" />}
          </div>
        ))}
      </div>
    </article>
  );
}

export function OpsUnifiedProductFlowChange({ focus }: OpsUnifiedProductFlowChangeProps) {
  return (
    <section className="gx-ops-flow-change" aria-labelledby={`ops-flow-change-${focus}`}>
      <div className="gx-ops-flow-change__heading">
        <div className="gx-ops-flow-change__icon"><GitMerge aria-hidden="true" /></div>
        <div>
          <span>P1-S02-T11 · 已确认产品决策</span>
          <h2 id={`ops-flow-change-${focus}`}>本轮双入口商品生产链改造</h2>
          <p>两个入口只负责获得商品机会或来源事实；认领后汇入同一商品生产主干，运营无需为了完成一件商品反复跳转多个专业页面。</p>
        </div>
      </div>

      <div className="gx-ops-flow-change__lanes" data-testid={`unified-flow-${focus}`}>
        <FlowLane title="链接采集 → 认领 → 智能编辑 → 发布" summary="已知货源，最快完成单品生产" steps={linkFlow} />
        <FlowLane title="选品器 → 认领 → 智能编辑 → 发布" summary="从市场机会批量筛出值得生产的商品" steps={selectionFlow} />
      </div>

      <div className="gx-ops-flow-change__merge">
        <GitMerge aria-hidden="true" />
        <div><strong>认领后统一汇流</strong><p>选品结果认领后与链接采集共用同一套商品主数据、平台版本、智能编辑、人工修订、审核冻结和发布预检，不创建两套互相漂移的数据。</p></div>
      </div>

      <div className="gx-ops-flow-change__comparison">
        <article>
          <CircleDot aria-hidden="true" /><div><h3>原来的使用方式</h3><p>把货源、类目、内容、定价、刊登准备等进阶工具当成固定步骤，用户需要反复查找同一商品并重新理解上下文。</p></div>
        </article>
        <article>
          <CheckCircle2 aria-hidden="true" /><div><h3>改造后的使用方式</h3><p>普通运营在一个商品生产工作台连续完成主任务；专业人员仍可进入独立中心配置规则、批量处理和解决异常。</p></div>
        </article>
      </div>

      <div className="gx-ops-flow-change__principle">
        <Sparkles aria-hidden="true" />
        <div><strong>进阶工具不再是主流程必经页</strong><p>货源配对、类目属性、内容图片、利润门禁和刊登校验保留，但定位改为规则配置、批量治理、异常处理和高级运营，而不是迫使每件商品逐页通关。</p></div>
      </div>

      <div className="gx-ops-flow-change__changes">
        <div className="gx-ops-flow-change__subheading"><SearchCheck aria-hidden="true" /><div><span>本轮代码与业务变更</span><h3>具体改了什么</h3></div></div>
        <div className="gx-ops-flow-change__table-wrap">
          <table>
            <thead><tr><th>改造范围</th><th>改造前</th><th>改造后</th></tr></thead>
            <tbody>{changeRows.map(([scope, before, after]) => <tr key={scope}><th scope="row">{scope}</th><td>{before}</td><td>{after}</td></tr>)}</tbody>
          </table>
        </div>
      </div>

      <div className="gx-ops-flow-change__changes">
        <div className="gx-ops-flow-change__subheading"><PackageCheck aria-hidden="true" /><div><span>官网与接口落地</span><h3>协作者应当在哪里看到什么</h3></div></div>
        <div className="gx-ops-flow-change__table-wrap">
          <table>
            <thead><tr><th>改造对象</th><th>官网入口</th><th>本轮落地能力</th><th>真实状态与边界</th></tr></thead>
            <tbody>{deliveryRows.map((row) => <tr key={`${row.scope}-${row.capabilityId}`}><th scope="row">{row.scope}</th><td><OpsOfficialWebsiteEntryReference capabilityId={row.capabilityId} samePageSection={"section" in row ? row.section : undefined} /></td><td>{row.delivered}</td><td>{row.status}</td></tr>)}</tbody>
          </table>
        </div>
        <div className="gx-ops-flow-change__api-notes">
          <strong>关键接口：</strong>
          <code>POST /api/v1/selection/projects</code>
          <code>PATCH /api/v1/selection/projects/:id</code>
          <code>POST /api/v1/selection/projects/:id/runs</code>
          <code>GET /api/v1/selection/runs/:id/results</code>
          <code>POST /api/v1/selection/results/:id/claim</code>
        </div>
      </div>

      <div className="gx-ops-flow-change__boundary">
        <Link2 aria-hidden="true" />
        <div><strong>当前可验证范围</strong><p>选品项目、运行结果、结果认领、链接上下文直达、统一智能编辑和零写入预检纳入本轮；真实采集执行终端、全自动 1688 页面抓取与真实 Ozon 商品写入仍属于后续生产接入。</p></div>
        <ShieldAlert aria-hidden="true" />
      </div>
    </section>
  );
}
