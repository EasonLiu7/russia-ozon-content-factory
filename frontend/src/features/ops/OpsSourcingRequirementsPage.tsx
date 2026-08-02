import {
  AlertTriangle,
  ArrowRight,
  Bot,
  Braces,
  CheckCircle2,
  CircleDot,
  Database,
  FileCheck2,
  Filter,
  Image,
  Layers3,
  Link2,
  ListChecks,
  PackageSearch,
  RefreshCw,
  ShieldCheck,
  Store,
  Workflow,
} from "lucide-react";

const collectionEntrances = [
  {
    title: "单商品采集",
    trigger: "粘贴 1688、供应商或其他货源商品链接",
    process: "即时抓取商品、SKU、价格阶梯、属性、图片、供应商与履约信息",
    result: "生成可校对的来源商品，允许继续自动生产或进入异常处理",
  },
  {
    title: "批量链接采集",
    trigger: "逐行粘贴、表格上传或 API 提交多个商品链接",
    process: "去重、并发限流、失败隔离、断点续跑，不因单条失败中断整批",
    result: "输出逐商品结果、失败原因和可重试任务，而不是只给成功数量",
  },
  {
    title: "关键词、类目与店铺采集",
    trigger: "关键词、类目、店铺、供应商或榜单作为候选池入口",
    process: "按价格、销量、上架时间、发货地、起批量等条件筛选与排序",
    result: "先形成候选商品池，人工或策略确认后再抓取详情，控制成本和噪声",
  },
  {
    title: "自动采集策略",
    trigger: "定时任务或事件触发，配置来源、范围、过滤、配额和去重规则",
    process: "增量扫描、预算与频率限制、风控熔断、验证码转人工、审计留痕",
    result: "持续补充可运营候选品，不制造重复商品或无边界爬取",
  },
  {
    title: "自有供应链导入",
    trigger: "Excel、CSV、开放 API、手工建档或自有供应商的 1688 链接",
    process: "字段映射、SKU 拆分、图片归档、必填校验、供应商与仓库关系建立",
    result: "进入自有供应链商品库；来源可不同，但后续标准化流程保持一致",
  },
];

const workflowSteps = [
  ["01", "发现与筛选", "形成候选池，控制采集范围与成本"],
  ["02", "抓取与取证", "保留原始响应、时间和来源定位"],
  ["03", "识别与清洗", "解析 SPU、SKU、属性、媒体与履约"],
  ["04", "标准化", "去重归并并建立可运营商品主数据"],
  ["05", "市场生产", "类目映射、本地化内容、图片与定价"],
  ["06", "持续监控", "检测来源变化，生成差异与处置任务"],
];

const fieldGroups = [
  {
    title: "商品与规格",
    items: ["来源商品 ID 与 URL", "标题与类目路径", "SPU/SKU 关系", "销售属性与非销售属性", "阶梯价、活动价与单位", "库存与起批量"],
  },
  {
    title: "供应商与履约",
    items: ["供应商与店铺身份", "经营年限与信用指标", "发货地与承诺时效", "运费模板与包邮条件", "退换货与售后信息", "代发、定制与样品能力"],
  },
  {
    title: "包装与合规",
    items: ["净重、毛重与尺寸", "包装层级与装箱数", "材质、品牌与型号", "危险品与敏感属性", "认证、知识产权与禁限售线索", "来源字段置信度"],
  },
  {
    title: "媒体与经营数据",
    items: ["主图、详情图、SKU 图与视频", "原始文件地址与本地归档", "销量、评价与复购线索", "上架和更新时间", "价格与规格历史", "抓取时间、方式与执行主体"],
  },
];

const dataLayers = [
  {
    icon: FileCheck2,
    title: "不可篡改的采集证据",
    badge: "审计层",
    body: "保存抓取时的原始响应、截图或文件、来源地址、时间、解析器版本与哈希。只追加，不作为用户日常编辑对象。",
  },
  {
    icon: RefreshCw,
    title: "可修订的当前来源商品",
    badge: "业务层",
    body: "承载当前可信的来源标题、规格、价格、图片和供应商信息。允许人工纠错、版本化和回看历史，但不能改写原始证据。",
  },
  {
    icon: Layers3,
    title: "可运营的标准商品与市场版本",
    badge: "运营层",
    body: "标准 SPU/SKU 与来源解耦，并派生 Ozon 等不同国家、语言和平台的类目、内容、图片、价格与刊登草稿。",
  },
];

const states = ["待排队", "采集中", "待解析", "待校对", "已完成", "部分成功", "可重试失败", "待人工接管", "已取消"];

const developerObjects = [
  ["CollectionTask", "一次单条、批量或策略采集的执行、配额、进度和失败摘要"],
  ["CaptureSnapshot", "原始证据、抓取上下文、内容哈希与解析器版本"],
  ["SourceProduct / Variant", "可修订的来源商品、SKU、价格、属性、媒体和履约事实"],
  ["Supplier / ProductSource", "供应商能力及标准商品与主货源、备用货源的关系"],
  ["MasterProduct / Variant", "去重归并后的平台无关标准 SPU/SKU"],
  ["MarketProductDraft", "面向国家、语言和平台的类目、属性、内容、图片与价格版本"],
  ["SourceChange", "价格、规格、库存、媒体或供应商变化的字段级差异与处置状态"],
];

const acceptance = [
  "单链接能获得带真实缩略图、SKU、属性、价格、供应商和履约信息的来源商品。",
  "批量任务中单条失败不会中断整批，失败项可单独重试且不会重复创建商品。",
  "关键词、类目或店铺采集必须先经过可配置筛选，能解释商品为何入选或被排除。",
  "系统能识别重复商品与同款候选，给出置信度和证据；低置信度必须人工确认。",
  "采集完成后自动建议标准 SPU/SKU、目标平台类目与属性，不要求用户从空白表单开始录入。",
  "来源中文事实、俄语市场内容和新市场图片并排可对照，所有自动结果允许人工修订并保留版本。",
  "来源价格或规格变化只生成字段级差异与影响范围，不得静默覆盖标准商品。",
  "验证码、限流、登录失效、页面改版和解析不完整均有明确状态、日志、恢复入口和人工接管路径。",
  "任何任务都受组织、业务空间、角色、数据范围、并发和配额隔离，并留下审计记录。",
  "未通过类目属性、合规、利润和内容门禁的商品不得自动进入刊登就绪状态。",
];

export function OpsSourcingRequirementsPage() {
  return (
    <section className="gx-ops-requirements" aria-labelledby="ops-sourcing-title">
      <header className="gx-ops-requirements__hero" id="overview">
        <div>
          <div className="gx-ops-requirements__meta">
            <span>PRD-SOURCING-001</span>
            <span>产品真源</span>
            <span>开发基线</span>
          </div>
          <p className="gx-ops-eyebrow"><PackageSearch size={15} /> 选品与货源 · 采集中心</p>
          <h1 id="ops-sourcing-title">货源采集：产品功能与开发需求</h1>
          <p className="gx-ops-requirements__lead">
            采集不是“把网页内容复制进系统”，而是从发现货源开始，形成可追溯、可修订、可持续同步的商品事实，
            并自动生产适用于不同国家和平台的标准商品、内容、图片与经营决策输入。
          </p>
        </div>
        <div className="gx-ops-requirements__summary" aria-label="需求摘要">
          <span><strong>5</strong> 类采集入口</span>
          <span><strong>3</strong> 层商品数据</span>
          <span><strong>9</strong> 个任务状态</span>
          <span><strong>0</strong> 次静默覆盖</span>
        </div>
      </header>

      <nav className="gx-ops-requirements__toc" aria-label="页面目录">
        <a href="#goal">业务目标</a><a href="#workflow">业务流程</a><a href="#entrances">功能入口</a>
        <a href="#fields">采集字段</a><a href="#automation">自动处理</a><a href="#model">数据模型</a>
        <a href="#ui">页面结构</a><a href="#engineering">开发约束</a><a href="#acceptance">完成标准</a>
      </nav>

      <main className="gx-ops-requirements__content">
        <section className="gx-ops-requirements__section" id="goal">
          <div className="gx-ops-requirements__section-heading"><CircleDot /><div><span>01 · 定位</span><h2>真实业务目标与边界</h2></div></div>
          <div className="gx-ops-requirements__two-column">
            <article className="gx-ops-requirements__panel gx-ops-requirements__panel--success">
              <h3>必须解决</h3>
              <ul><li>让运营快速获得符合条件的真实货源候选，而非逐页复制。</li><li>自动识别商品、SKU、属性、价格、履约和媒体，降低人工录入。</li><li>把来源事实转成可运营的标准商品，并自动生产目标市场版本。</li><li>持续发现价格、规格和供应商变化，支持有依据的运营决策。</li></ul>
            </article>
            <article className="gx-ops-requirements__panel gx-ops-requirements__panel--warning">
              <h3>明确不是</h3>
              <ul><li>不是只保存链接、标题和图片的简易导入器。</li><li>不是采集完成后要求用户重新手填全部俄语内容。</li><li>不是绕过平台登录、验证码、频控或知识产权限制的爬虫。</li><li>不是采到变化就直接覆盖标准商品和已审核市场版本。</li></ul>
            </article>
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="workflow">
          <div className="gx-ops-requirements__section-heading"><Workflow /><div><span>02 · 主链路</span><h2>从货源发现到持续运营</h2></div></div>
          <div className="gx-ops-requirements__workflow">
            {workflowSteps.map(([number, title, body], index) => <article key={number}><b>{number}</b><h3>{title}</h3><p>{body}</p>{index < workflowSteps.length - 1 && <ArrowRight aria-hidden="true" />}</article>)}
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="entrances">
          <div className="gx-ops-requirements__section-heading"><Link2 /><div><span>03 · 入口</span><h2>五类采集方式必须共用同一事实底座</h2></div></div>
          <div className="gx-ops-requirements__entrances" data-testid="collection-entrances">
            {collectionEntrances.map((item, index) => <article key={item.title}><span>ENTRY-{String(index + 1).padStart(2, "0")}</span><h3>{item.title}</h3><dl><div><dt>输入</dt><dd>{item.trigger}</dd></div><div><dt>系统处理</dt><dd>{item.process}</dd></div><div><dt>产出</dt><dd>{item.result}</dd></div></dl></article>)}
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="fields">
          <div className="gx-ops-requirements__section-heading"><Database /><div><span>04 · 数据</span><h2>完整采集字段，而非商品标题加图片</h2></div></div>
          <div className="gx-ops-requirements__field-grid">
            {fieldGroups.map((group) => <article key={group.title}><h3>{group.title}</h3><ul>{group.items.map((item) => <li key={item}><CheckCircle2 />{item}</li>)}</ul></article>)}
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="automation">
          <div className="gx-ops-requirements__section-heading"><Bot /><div><span>05 · 自动化</span><h2>采集完成后系统应主动完成什么</h2></div></div>
          <div className="gx-ops-requirements__automation-grid">
            <article><Filter /><h3>解析、清洗与置信度</h3><p>统一单位与数值，拆分 SPU/SKU，识别销售属性、重量尺寸和价格口径；每个推断字段都保留来源与置信度。</p></article>
            <article><PackageSearch /><h3>去重与同款识别</h3><p>结合来源 ID、标题、属性、图片指纹和型号识别重复与同款；只给建议，不在证据不足时强行合并。</p></article>
            <article><Store /><h3>标准商品与货源关系</h3><p>建议标准 SPU/SKU，将一个商品绑定主货源和备用货源；货源变化不改变标准商品身份。</p></article>
            <article><Braces /><h3>类目与属性映射</h3><p>根据来源类目、标题、属性和图片推荐 Ozon 等目标平台类目，自动填充可推导属性，缺失必填项进入异常队列。</p></article>
            <article><Bot /><h3>目标市场内容</h3><p>保留中文来源事实，同时生成俄语标题、卖点和描述；人工审核的是自动结果，而不是从空白开始填写。</p></article>
            <article><Image /><h3>目标市场图片</h3><p>归档来源媒体，生成翻译、去中文、背景与版式适配任务；原图、生成图、人工选择和审核记录可追溯。</p></article>
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="model">
          <div className="gx-ops-requirements__section-heading"><Layers3 /><div><span>06 · 真源</span><h2>证据、来源业务对象与运营版本严格分层</h2></div></div>
          <div className="gx-ops-requirements__layers">
            {dataLayers.map(({ icon: Icon, title, badge, body }) => <article key={title}><Icon /><span>{badge}</span><h3>{title}</h3><p>{body}</p></article>)}
          </div>
          <div className="gx-ops-requirements__rule"><AlertTriangle /><div><strong>不得静默覆盖标准商品</strong><p>任何价格、库存、规格、属性或图片变化都生成字段级差异、影响商品与建议动作；由规则或人工确认后创建新版本。</p></div></div>
        </section>

        <section className="gx-ops-requirements__section" id="ui">
          <div className="gx-ops-requirements__section-heading"><ListChecks /><div><span>07 · 交互</span><h2>协作者要实现的页面结构</h2></div></div>
          <div className="gx-ops-requirements__ui-grid">
            <article><h3>采集中心首页</h3><p>顶部显示单链接、批量、候选池、自动策略、自有导入五个主动作；下方显示任务、异常、配额与最近变化。</p></article>
            <article><h3>候选商品池</h3><p>以真实缩略图为第一识别信息，展示来源、标题、价格、销量、供应商、发货地、入选理由、风险与去重状态。</p></article>
            <article><h3>任务中心</h3><p>支持筛选、暂停、继续、取消、失败重试和人工接管；批次可展开到单商品，展示进度和机器可读错误码。</p></article>
            <article><h3>商品详情工作台</h3><p>固定展示原始证据、当前来源、标准商品、平台版本、变化历史五个页签，并排对照而非反复跳转。</p></article>
          </div>
          <div className="gx-ops-requirements__states"><strong>任务状态</strong>{states.map((state) => <span key={state}>{state}</span>)}</div>
        </section>

        <section className="gx-ops-requirements__section" id="engineering">
          <div className="gx-ops-requirements__section-heading"><ShieldCheck /><div><span>08 · 工程</span><h2>核心业务对象与不可妥协的约束</h2></div></div>
          <div className="gx-ops-requirements__object-table" role="table" aria-label="核心业务对象">
            {developerObjects.map(([name, description]) => <div role="row" key={name}><code role="cell">{name}</code><p role="cell">{description}</p></div>)}
          </div>
          <div className="gx-ops-requirements__constraints">
            <p><strong>隔离：</strong>所有对象必须包含组织和业务空间归属，查询、任务与媒体存储不得跨租户。</p>
            <p><strong>幂等：</strong>相同来源、同一任务重试不得重复建档；批量导入需提供幂等键与冲突结果。</p>
            <p><strong>韧性：</strong>第三方限流、超时、验证码、登录失效和页面改版必须可观察、可恢复、可人工接管。</p>
            <p><strong>合规：</strong>凭证加密、最小权限、速率与预算上限、审计日志、删除与媒体授权边界缺一不可。</p>
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="acceptance">
          <div className="gx-ops-requirements__section-heading"><CheckCircle2 /><div><span>09 · DoD</span><h2>完成标准与验收场景</h2></div></div>
          <ol className="gx-ops-requirements__acceptance">
            {acceptance.map((item, index) => <li key={item}><span>{String(index + 1).padStart(2, "0")}</span><p>{item}</p></li>)}
          </ol>
          <footer className="gx-ops-requirements__footer-note">
            <strong>光序的核心竞争力</strong>
            <p>不是“也能采集”，而是把多来源事实自动转化为可审核、可批量、可恢复、可持续同步的多市场商品生产线；人工专注处理例外和决策。</p>
          </footer>
        </section>
      </main>
    </section>
  );
}
