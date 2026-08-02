import {
  AlertTriangle,
  ArrowRight,
  BarChart3,
  Bot,
  Braces,
  Calculator,
  CheckCircle2,
  CircleDot,
  ClipboardCheck,
  Database,
  FileCheck2,
  Filter,
  FlaskConical,
  Gauge,
  Image,
  Layers3,
  Link2,
  ListChecks,
  PackageSearch,
  RefreshCw,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  Store,
  Tags,
  TrendingUp,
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

const selectionCapabilities = [
  {
    icon: TrendingUp,
    title: "市场机会中心",
    goal: "回答哪个国家、平台、类目和价格带值得进入，而不是先采一堆商品再凭感觉判断。",
    functions: ["国家、平台、类目与周期筛选", "搜索量、趋势、供给量和价格带", "TOP 商品销量、销售额与评论门槛", "品牌集中度、广告竞争度与风险", "高潜力、可测试、观察和暂缓机会榜"],
    result: "运营可从机会直接创建关键词监控、采集任务或候选商品池。",
  },
  {
    icon: Tags,
    title: "关键词与类目机会库",
    goal: "把一次性调研升级为可持续更新、可复用的市场资产。",
    functions: ["中文词、俄语词、同义词和否定词", "所属类目、主流价格带与季节标签", "搜索量和供需指数时间序列", "关联候选商品、订阅和刷新频率", "数据来源、更新时间、完整度与可信度"],
    result: "关键词和类目变化可持续监控，不依赖个人表格反复调研。",
  },
  {
    icon: PackageSearch,
    title: "候选商品池",
    goal: "用图片和证据快速识别商品，并把市场机会与真实货源放在同一决策面板。",
    functions: ["真实缩略图、来源标题与目标语言标题", "1688 货源和 Ozon 竞品关系", "市场分、利润分、风险和数据完整度", "入选或排除原因与下一步动作", "负责人、状态、批量处理和人工备注"],
    result: "运营能解释每个候选为何入选、缺什么数据、下一步该做什么。",
  },
  {
    icon: Gauge,
    title: "可解释评分引擎",
    goal: "评分是有证据、可版本化的决策辅助，不是隐藏公式给出的伪精确数字。",
    functions: ["市场需求、竞争、利润、物流和风险维度", "差异化、合规与供应稳定度", "按国家、平台、类目配置权重", "缺失数据降置信度而非默认满分", "规则版本、重算影响和历史结论冻结"],
    result: "自动计算分与人工修正分必须分开显示",
  },
  {
    icon: Calculator,
    title: "单品经济模型与选品门禁",
    goal: "在采样和上架前算清真实成本、汇率风险和可承受广告空间。",
    functions: ["采购、包材、国内和跨境物流成本", "佣金、服务费、广告、税费和退货准备", "乐观、基准、悲观三套测算", "单件利润、利润率、月利润和盈亏平衡 ROAS", "低利润、超重、高退货和合规阻断"],
    result: "不满足利润和风险底线的商品无法伪装成可上架候选。",
  },
  {
    icon: FlaskConical,
    title: "小批量测试管理",
    goal: "把建议测试数量变成有预算、有目标、有停止条件的真实实验。",
    functions: ["测试批次、数量、预算和价格", "广告预算与目标加购、转化、取消和退货指标", "开始、结束、复盘时间和负责人", "扩大、再次测试、优化或淘汰结论", "同类测试对照和模型结果回写"],
    result: "每次测试都能证明假设是否成立，而不是只记录上架数量。",
  },
  {
    icon: BarChart3,
    title: "Listing 优化闭环",
    goal: "选品结论必须接受真实经营数据验证，并转化为可追踪的优化任务。",
    functions: ["低加购、低转化、高取消、高退货和排名下降诊断", "同一商品允许多个问题标签并存", "主图、标题、价格、详情、评价、广告和履约任务", "优化前后版本、指标和归因对照", "有效策略沉淀为类目模板"],
    result: "市场调研、选品、测试和经营结果形成持续学习闭环。",
  },
];

const collectionDataDomains = [
  {
    title: "Ozon 市场端",
    source: "关键词、类目、榜单、搜索结果和竞品商品",
    items: ["商品 ID、链接、标题、图片、品牌与卖家", "类目、属性、标价、折后价和价格带", "搜索量、趋势、在售商品数和自然/广告位置", "TOP20 销量、销售额、均价、评论中位数与评分均值", "品牌卖家占比、广告位占比、促销与配送承诺"],
    output: "市场机会、竞品样本、价格带和关键词类目时间序列",
  },
  {
    title: "Ozon 店铺经营端",
    source: "组织已授权的 Ozon Seller API、分析后台或合规导入",
    items: ["访问量和商品卡访客", "加购率、下单率、订单数和销售额", "取消、退货、评分、评论和搜索排名", "广告消耗、ROAS、库存与履约表现", "统计周期、店铺、仓库和活动上下文"],
    output: "单品经营时间序列、异常诊断和 Listing 优化复盘",
  },
  {
    title: "1688 货源端",
    source: "单链接、批量链接、关键词类目、供应商店铺和自有供应链",
    items: ["商品 ID、URL、标题、图片、类目和 SKU", "阶梯价、MOQ、库存、活动价和计价单位", "重量、尺寸、材质、包装和装箱数量", "供应商、经营年限、所在地、响应与履约能力", "发货时效、退换、代发、定制、认证和更新时间"],
    output: "可修订来源商品、供应商档案、主备货源和变化记录",
  },
  {
    title: "派生指标层",
    source: "由有版本的数据快照和规则计算，不作为外部采集字段伪造",
    items: ["供需指数、市场容量和综合机会分", "下单转化率、客单价、取消率和退货率", "单件总成本、利润、利润率和盈亏平衡 ROAS", "八维选品评分、排名、结论和建议测试量", "数据完整度、可信度、风险和变化影响范围"],
    output: "可解释的选品结论、门禁结果和下一步动作",
  },
];

const collectionFilters = [
  "国家、平台、站点、店铺和目标仓库",
  "一级、二级、叶子类目和中文/俄语关键词",
  "售价、采购价、销量、销售额、评论数和评分区间",
  "上架时间、趋势、自然排名、广告位和促销状态",
  "发货地、重量、体积、物流属性、MOQ 和库存",
  "供应商所在地、经营年限、信用、履约和代发能力",
  "品牌、认证、敏感属性、知识产权和禁限售规则",
  "最大数量、翻页深度、刷新频率、预算、配额和去重策略",
];

const rolloutPriorities = [
  ["P0 · 选品决策基础", "市场任务与快照、指标字典、关键词类目机会库、候选池、利润模型、可解释评分和门禁。"],
  ["P1 · 供应端连接", "1688 商品/SKU、供应商履约、主备货源、竞品匹配、图片识别、去重和变化监控。"],
  ["P2 · 经营学习闭环", "店铺经营同步、小批量测试、多人优化任务、版本对照、归因与策略模板沉淀。"],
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
  ["MarketResearchSnapshot", "关键词、类目、竞品样本、统计周期、来源与市场聚合指标"],
  ["KeywordOpportunity", "关键词同义词、趋势、价格带、机会分、订阅和候选关联"],
  ["SelectionCandidate / Score", "候选商品、评分证据、规则版本、人工修正、门禁与决策历史"],
  ["SelectionExperiment", "小批量测试的预算、目标、样本、结果、停止条件和模型回写"],
  ["SourceProduct / Variant", "可修订的来源商品、SKU、价格、属性、媒体和履约事实"],
  ["Supplier / ProductSource", "供应商能力及标准商品与主货源、备用货源的关系"],
  ["MasterProduct / Variant", "去重归并后的平台无关标准 SPU/SKU"],
  ["MarketProductDraft", "面向国家、语言和平台的类目、属性、内容、图片与价格版本"],
  ["SourceChange", "价格、规格、库存、媒体或供应商变化的字段级差异与处置状态"],
  ["ListingOptimizationTask", "经营异常、优化动作、负责人、前后版本、指标对照和复盘结论"],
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
  "市场机会页能追溯关键词、类目、竞品样本、统计周期、数据来源和指标计算口径。",
  "候选池以真实缩略图为主识别信息，并显示市场、利润、风险、完整度、入选原因和下一步动作。",
  "选品自动分、人工修正分和最终结论分别保存；规则变更不覆盖历史评分和测试决策。",
  "利润模型覆盖采购、包装、全程物流、平台费、广告、税费、退货准备与汇率情景，低利润候选被门禁阻断。",
  "小批量测试具备预算、指标、停止条件和复盘结论，结果可回写但不得静默改变历史规则版本。",
  "Listing 优化允许同一商品存在多个问题和任务，并可比较优化前后版本、经营指标与归因依据。",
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
          <span><strong>7</strong> 项选品能力</span>
          <span><strong>4</strong> 类数据域</span>
          <span><strong>0</strong> 次静默覆盖</span>
        </div>
      </header>

      <nav className="gx-ops-requirements__toc" aria-label="页面目录">
        <a href="#goal">业务目标</a><a href="#workflow">业务流程</a><a href="#entrances">功能入口</a>
        <a href="#selection">选品能力</a><a href="#data-scope">数据范围</a><a href="#fields">货源字段</a>
        <a href="#automation">自动处理</a><a href="#rules">策略规则</a><a href="#model">数据模型</a>
        <a href="#ui">页面结构</a><a href="#engineering">开发约束</a><a href="#rollout">落地顺序</a><a href="#acceptance">完成标准</a>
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

        <section className="gx-ops-requirements__section" id="selection">
          <div className="gx-ops-requirements__section-heading"><TrendingUp /><div><span>04 · 选品</span><h2>选品能力必须形成经营闭环</h2></div></div>
          <p className="gx-ops-requirements__section-intro">
            采集只是获得事实，选品必须进一步回答市场值不值得进入、哪件商品值得测试、利润是否成立、风险是否可控，
            并用上架后的真实经营结果反向修正判断。
          </p>
          <div className="gx-ops-requirements__capability-grid" data-testid="selection-capabilities">
            {selectionCapabilities.map(({ icon: Icon, title, goal, functions, result }) => (
              <article key={title}>
                <div className="gx-ops-requirements__card-title"><Icon /><h3>{title}</h3></div>
                <p>{goal}</p>
                <ul>{functions.map((item) => <li key={item}><CheckCircle2 />{item}</li>)}</ul>
                <footer><strong>完成结果</strong><span>{result}</span></footer>
              </article>
            ))}
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="data-scope">
          <div className="gx-ops-requirements__section-heading"><Database /><div><span>05 · 数据域</span><h2>采集数据必须覆盖市场、经营与供应端</h2></div></div>
          <p className="gx-ops-requirements__section-intro">
            外部采集事实、授权店铺经营数据和系统派生指标必须分层保存。派生分数不能伪装成采集值，任何指标都必须能追溯统计周期、来源和计算规则。
          </p>
          <div className="gx-ops-requirements__data-domains">
            {collectionDataDomains.map((domain) => (
              <article key={domain.title}>
                <div><h3>{domain.title}</h3><span>{domain.source}</span></div>
                <ul>{domain.items.map((item) => <li key={item}>{item}</li>)}</ul>
                <p><strong>形成：</strong>{domain.output}</p>
              </article>
            ))}
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="fields">
          <div className="gx-ops-requirements__section-heading"><Database /><div><span>06 · 货源字段</span><h2>完整采集字段，而非商品标题加图片</h2></div></div>
          <div className="gx-ops-requirements__field-grid">
            {fieldGroups.map((group) => <article key={group.title}><h3>{group.title}</h3><ul>{group.items.map((item) => <li key={item}><CheckCircle2 />{item}</li>)}</ul></article>)}
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="automation">
          <div className="gx-ops-requirements__section-heading"><Bot /><div><span>07 · 自动化</span><h2>采集完成后系统应主动完成什么</h2></div></div>
          <div className="gx-ops-requirements__automation-grid">
            <article><Filter /><h3>解析、清洗与置信度</h3><p>统一单位与数值，拆分 SPU/SKU，识别销售属性、重量尺寸和价格口径；每个推断字段都保留来源与置信度。</p></article>
            <article><PackageSearch /><h3>去重与同款识别</h3><p>结合来源 ID、标题、属性、图片指纹和型号识别重复与同款；只给建议，不在证据不足时强行合并。</p></article>
            <article><Store /><h3>标准商品与货源关系</h3><p>建议标准 SPU/SKU，将一个商品绑定主货源和备用货源；货源变化不改变标准商品身份。</p></article>
            <article><Braces /><h3>类目与属性映射</h3><p>根据来源类目、标题、属性和图片推荐 Ozon 等目标平台类目，自动填充可推导属性，缺失必填项进入异常队列。</p></article>
            <article><Bot /><h3>目标市场内容</h3><p>保留中文来源事实，同时生成俄语标题、卖点和描述；人工审核的是自动结果，而不是从空白开始填写。</p></article>
            <article><Image /><h3>目标市场图片</h3><p>归档来源媒体，生成翻译、去中文、背景与版式适配任务；原图、生成图、人工选择和审核记录可追溯。</p></article>
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="rules">
          <div className="gx-ops-requirements__section-heading"><SlidersHorizontal /><div><span>08 · 策略</span><h2>指标、权重、门禁和采集条件必须可配置</h2></div></div>
          <div className="gx-ops-requirements__rules-layout">
            <article>
              <h3>市场机会规则</h3>
              <p>供需指数以搜索量和在售供给量为基础；综合机会由市场容量、竞争难度、利润潜力和风险共同构成。所有指标先统一周期与统计口径。</p>
              <dl><div><dt>机会维度</dt><dd>市场容量 30% · 反向竞争 25% · 利润潜力 30% · 反向风险 15%</dd></div><div><dt>结果分层</dt><dd>高潜力 · 可测试 · 观察 · 暂缓</dd></div></dl>
            </article>
            <article>
              <h3>候选评分规则</h3>
              <p>八维评分仅作为可解释决策辅助；缺少关键事实时显示数据不足，不允许以默认分数制造精确结论。</p>
              <dl><div><dt>核心权重</dt><dd>市场需求 20% · 竞争 15% · 利润 20% · 物流 10% · 退货 10% · 合规 10% · 差异化 10% · 供应稳定 5%</dd></div><div><dt>强制要求</dt><dd>自动计算分与人工修正分必须分开显示</dd></div></dl>
            </article>
            <article>
              <h3>利润与风险门禁</h3>
              <p>基于售价、汇率、采购、包装、物流、佣金、服务费、广告、税费和退货准备测算，不使用只看采购价的虚假利润。</p>
              <dl><div><dt>计算输出</dt><dd>单件成本、利润率、月利润、盈亏平衡 ROAS 与三种情景</dd></div><div><dt>阻断条件</dt><dd>低利润、超重超体积、高退货、高合规风险和关键数据缺失</dd></div></dl>
            </article>
          </div>
          <div className="gx-ops-requirements__filter-panel">
            <div><Search /><div><strong>采集任务筛选条件</strong><p>创建任务时必须明确范围、成本和停止边界，禁止无条件全量抓取。</p></div></div>
            <ul>{collectionFilters.map((item) => <li key={item}>{item}</li>)}</ul>
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="model">
          <div className="gx-ops-requirements__section-heading"><Layers3 /><div><span>09 · 真源</span><h2>证据、来源业务对象与运营版本严格分层</h2></div></div>
          <div className="gx-ops-requirements__layers">
            {dataLayers.map(({ icon: Icon, title, badge, body }) => <article key={title}><Icon /><span>{badge}</span><h3>{title}</h3><p>{body}</p></article>)}
          </div>
          <div className="gx-ops-requirements__rule"><AlertTriangle /><div><strong>不得静默覆盖标准商品</strong><p>任何价格、库存、规格、属性或图片变化都生成字段级差异、影响商品与建议动作；由规则或人工确认后创建新版本。</p></div></div>
        </section>

        <section className="gx-ops-requirements__section" id="ui">
          <div className="gx-ops-requirements__section-heading"><ListChecks /><div><span>10 · 交互</span><h2>协作者要实现的页面结构</h2></div></div>
          <div className="gx-ops-requirements__ui-grid">
            <article><h3>采集中心首页</h3><p>顶部显示单链接、批量、候选池、自动策略、自有导入五个主动作；下方显示任务、异常、配额与最近变化。</p></article>
            <article><h3>市场机会与关键词库</h3><p>以趋势、供需、价格带和风险形成机会榜；可订阅关键词、查看历史快照并直接创建候选池。</p></article>
            <article><h3>候选商品池</h3><p>以真实缩略图为第一识别信息，展示来源、标题、价格、销量、供应商、发货地、入选理由、风险与去重状态。</p></article>
            <article><h3>任务中心</h3><p>支持筛选、暂停、继续、取消、失败重试和人工接管；批次可展开到单商品，展示进度和机器可读错误码。</p></article>
            <article><h3>商品详情工作台</h3><p>固定展示原始证据、当前来源、标准商品、平台版本、变化历史五个页签，并排对照而非反复跳转。</p></article>
            <article><h3>利润、评分与测试</h3><p>展示成本瀑布、三套利润情景、评分证据、门禁原因、测试批次和上架后复盘，不把结果藏在多个页面。</p></article>
          </div>
          <div className="gx-ops-requirements__states"><strong>任务状态</strong>{states.map((state) => <span key={state}>{state}</span>)}</div>
        </section>

        <section className="gx-ops-requirements__section" id="engineering">
          <div className="gx-ops-requirements__section-heading"><ShieldCheck /><div><span>11 · 工程</span><h2>核心业务对象与不可妥协的约束</h2></div></div>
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

        <section className="gx-ops-requirements__section" id="rollout">
          <div className="gx-ops-requirements__section-heading"><ClipboardCheck /><div><span>12 · 交付</span><h2>落地优先级</h2></div></div>
          <p className="gx-ops-requirements__section-intro">开发顺序必须先建立可信数据和决策闭环，再扩大采集平台和自动化范围；不能先做漂亮大屏再补数据口径。</p>
          <div className="gx-ops-requirements__priority-list">
            {rolloutPriorities.map(([title, body], index) => <article key={title}><span>{String(index + 1).padStart(2, "0")}</span><div><h3>{title}</h3><p>{body}</p></div></article>)}
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="acceptance">
          <div className="gx-ops-requirements__section-heading"><CheckCircle2 /><div><span>13 · DoD</span><h2>完成标准与验收场景</h2></div></div>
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
