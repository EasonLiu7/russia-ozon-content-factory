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
  Route,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  Store,
  Tags,
  TrendingUp,
  Workflow,
} from "lucide-react";
import { StickyAnchorNavigation } from "@/shared/components/StickyAnchorNavigation";
import { CAPABILITY_CATALOG } from "../../app/capabilityCatalog";
import { OpsNavigationArchitectureRequirements } from "./OpsNavigationArchitectureRequirements";
import { OpsRequirementScenarioCatalog, OpsScenarioReferences } from "./OpsRequirementScenarioCatalog";
import { OpsUnifiedProductFlowChange } from "./OpsUnifiedProductFlowChange";

const sourcingRequirementSections = [
  { id: "navigation-architecture", label: "官网信息架构" },
  { id: "goal", label: "业务目标" },
  { id: "architecture", label: "功能树" },
  { id: "workflow", label: "业务流程" },
  { id: "methods", label: "十二种预设" },
  { id: "entrances", label: "采集入口" },
  { id: "selection", label: "经营闭环" },
  { id: "data-scope", label: "数据范围" },
  { id: "fields", label: "货源字段" },
  { id: "automation", label: "自动处理" },
  { id: "rules", label: "策略规则" },
  { id: "model", label: "数据模型" },
  { id: "ui", label: "页面结构" },
  { id: "engineering", label: "开发约束" },
  { id: "contracts", label: "交付矩阵" },
  { id: "acceptance", label: "完成标准" },
] as const;

const collectionEntrances = [
  {
    title: "单商品采集",
    trigger: "粘贴 1688、供应商或其他货源商品链接",
    process: "即时抓取商品、商品规格（SKU）、价格阶梯、属性、图片、供应商与履约信息",
    result: "生成可校对、可修订的来源商品；用户接纳后才可显式推送候选商品",
  },
  {
    title: "批量链接采集",
    trigger: "逐行粘贴、表格上传或接口提交多个商品链接",
    process: "去重、并发限流、失败隔离、断点续跑，不因单条失败中断整批",
    result: "输出逐商品结果、失败原因和可重试任务，而不是只给成功数量",
  },
  {
    title: "关键词、类目与店铺采集",
    trigger: "关键词、类目、店铺、供应商或榜单作为商品发现范围",
    process: "按价格、销量、上架时间、发货地、起批量等条件筛选与排序",
    result: "先形成采集发现结果；展开详情后形成来源商品，不能直接创建候选商品",
  },
  {
    title: "自动采集策略",
    trigger: "定时任务或事件触发，配置来源、范围、过滤、配额和去重规则",
    process: "增量扫描、预算与频率限制、风控熔断、验证码转人工、审计留痕",
    result: "持续补充带范围和版本的发现结果与来源商品，不自动生成候选商品、标准商品或人工智能任务",
  },
  {
    title: "自有供应链导入",
    trigger: "Excel 或 CSV 文件、开放接口、手工建档或自有供应商的 1688 链接",
    process: "字段映射、商品规格拆分、图片归档、必填校验、供应商与仓库关系建立",
    result: "形成自有供应链来源商品；用户可选择认领、标准化或保留为来源资产",
  },
];

const selectionCapabilities = [
  {
    icon: TrendingUp,
    title: "市场机会中心",
    goal: "回答哪个国家、平台、类目和价格带值得进入，而不是先采一堆商品再凭感觉判断。",
    functions: ["国家、平台、类目与周期筛选", "搜索量、趋势、供给量和价格带", "头部商品销量、销售额与评论门槛", "品牌集中度、广告竞争度与风险", "高潜力、可测试、观察和暂缓机会榜"],
    result: "运营可从机会创建关键词监控、采集任务或商品展开任务；机会本身不得直接成为候选商品。",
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
    title: "商品结果池与候选交接",
    goal: "用图片和证据识别具体的选品商品结果，并由用户决定哪些结果值得长期保存为候选商品。",
    functions: ["真实缩略图、来源标题与目标语言摘要", "市场商品、1688 来源与竞品证据", "市场分、利润先验、风险和数据完整度", "推荐/观察/淘汰原因与人工改判", "保存、7+7 天保留、版本比较、批量幂等推送"],
    result: "运营能解释每个商品结果为何入选、缺什么数据，并显式完成“选品商品结果 → 候选商品”或“来源商品 → 候选商品”的交接。",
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
    functions: ["采购、包材、国内和跨境物流成本", "佣金、服务费、广告、税费和退货准备", "乐观、基准、悲观三套测算", "单件利润、利润率、月利润和盈亏平衡广告投入产出比", "用户可选的低利润、超重、高退货和合规条件"],
    result: "只有用户为本次项目主动启用的条件才影响推荐、观察或淘汰分级；未启用或未测算不阻止生成候选商品或标准商品草稿。",
  },
  {
    icon: FlaskConical,
    title: "下游反馈引用：小批量测试",
    goal: "在本页读取下游实验摘要，用真实经营结果校准选品规则；完整实验管理属于运营实验入口。",
    functions: ["测试批次、数量、预算和价格", "广告预算与目标加购、转化、取消和退货指标", "开始、结束、复盘时间和负责人", "扩大、再次测试、优化或淘汰结论", "同类测试对照和模型结果回写"],
    result: "本页只显示实验状态、关键结论和返回选品规则的建议，不在选品与采集页创建或管理完整实验。",
  },
  {
    icon: BarChart3,
    title: "下游反馈引用：商品刊登优化",
    goal: "在本页读取下游经营异常和优化结论，用于验证选品假设；完整任务管理属于刊登与店铺运营入口。",
    functions: ["低加购、低转化、高取消、高退货和排名下降诊断", "同一商品允许多个问题标签并存", "主图、标题、价格、详情、评价、广告和履约任务", "优化前后版本、指标和归因对照", "有效策略沉淀为类目模板"],
    result: "本页只显示关联商品、问题标签、前后指标和规则回写摘要，不在上游页面维护完整的商品刊登优化任务。",
  },
];

const collectionDataDomains = [
  {
    title: "Ozon 市场端",
    source: "关键词、类目、榜单、搜索结果和竞品商品",
    items: ["商品编号、链接、标题、图片、品牌与卖家", "类目、属性、标价、折后价和价格带", "搜索量、趋势、在售商品数和自然/广告位置", "前 20 件商品的销量、销售额、均价、评论中位数与评分均值", "品牌卖家占比、广告位占比、促销与配送承诺"],
    output: "市场机会、竞品样本、价格带和关键词类目时间序列",
  },
  {
    title: "Ozon 店铺经营端",
    source: "组织已授权的 Ozon 卖家接口、分析后台或合规导入",
    items: ["访问量和商品卡访客", "加购率、下单率、订单数和销售额", "取消、退货、评分、评论和搜索排名", "广告消耗、广告投入产出比、库存与履约表现", "统计周期、店铺、仓库和活动上下文"],
    output: "单品经营时间序列、异常诊断和商品刊登优化复盘",
  },
  {
    title: "1688 货源端",
    source: "单链接、批量链接、关键词类目、供应商店铺和自有供应链",
    items: ["商品编号、商品链接、标题、图片、类目和商品规格", "阶梯价、最小起订量、库存、活动价和计价单位", "重量、尺寸、材质、包装和装箱数量", "供应商、经营年限、所在地、响应与履约能力", "发货时效、退换、代发、定制、认证和更新时间"],
    output: "可修订来源商品、供应商档案、主备货源和变化记录",
  },
  {
    title: "派生指标层",
    source: "由有版本的数据快照和规则计算，不作为外部采集字段伪造",
    items: ["供需指数、市场容量和综合机会分", "下单转化率、客单价、取消率和退货率", "单件总成本、利润、利润率和盈亏平衡广告投入产出比", "八维选品评分、排名、结论和建议测试量", "数据完整度、可信度、风险和变化影响范围"],
    output: "可解释的选品结论、门禁结果和下一步动作",
  },
];

const collectionFilters = [
  "国家、平台、站点、店铺和目标仓库",
  "一级、二级、叶子类目和中文/俄语关键词",
  "售价、采购价、销量、销售额、评论数和评分区间",
  "上架时间、趋势、自然排名、广告位和促销状态",
  "发货地、重量、体积、物流属性、最小起订量和库存",
  "供应商所在地、经营年限、信用、履约和代发能力",
  "品牌、认证、敏感属性、知识产权和禁限售规则",
  "最大数量、翻页深度、刷新频率、预算、配额和去重策略",
];

const rolloutPriorities = [
  ["第一优先级 · 选品决策基础", "市场任务与快照、指标字典、关键词类目机会库、候选池、利润模型、可解释评分和门禁。"],
  ["第二优先级 · 供应端连接", "1688 商品与商品规格、供应商履约、主备货源、竞品匹配、图片识别、去重和变化监控。"],
  ["第三优先级 · 经营学习闭环", "店铺经营同步、小批量测试、多人优化任务、版本对照、归因与策略模板沉淀。"],
];

const workflowSteps = [
  ["01", "保存选品项目", "冻结目标市场、预设、条件、权重、门禁、缺失策略和配额"],
  ["02", "试算与运行", "显示数据源、覆盖、预计商品数、调用量和费用后创建不可变运行"],
  ["03", "机会信号", "保留类目、关键词、价格带、店铺或供应商机会，不伪造具体商品规格"],
  ["04", "展开具体商品", "把机会展开为市场商品或来源商品；部分失败可续跑"],
  ["05", "评分与分级", "以证据、规则版本和用户门禁给出推荐、观察或淘汰"],
  ["06", "保存或交接", "临时结果可保存、比较、导出或幂等推送候选商品"],
];

const fieldGroups = [
  {
    title: "选品项目与版本",
    items: ["项目编号、名称、组织和业务空间", "目标国家、平台、站点与业务范围", "预设、条件、权重和用户硬门禁", "缺失数据策略与分级阈值", "业务版本、并发版本标记、负责人和团队权限", "定时计划、额度、时区和启停状态"],
  },
  {
    title: "运行与机会信号",
    items: ["运行编号、项目版本与冻结输入快照", "执行尝试、执行分片、覆盖率、费用与数据截止时间", "信号类型、范围、指标、来源与置信度", "信号保留与商品展开状态", "展开条件、数量/预算上限与结果关系", "失败分片、责任主体和恢复动作"],
  },
  {
    title: "商品结果与决策",
    items: ["具体市场/来源商品强身份键", "真实缩略图、来源定位和原始标题", "命中预设、分项分、系统分与人工修正分", "推荐/观察/淘汰和原因", "保留、推送、版本比较与审计", "缺失原因、证据覆盖与规则版本"],
  },
  {
    title: "保留与候选交接",
    items: ["运行完成时间、取消保存时间与统一标准时间下的到期时间", "临时/已保存/回收站/已清理", "保留锁、恢复时间与清理墓碑", "推送意图、幂等键和逐项结果", "候选关联、疑似重复与人工选择", "持久化素材、转换版本和下游引用"],
  },
  {
    title: "商品与规格",
    items: ["来源商品编号与链接", "标题与类目路径", "标准商品与商品规格关系", "销售属性与非销售属性", "阶梯价、活动价与单位", "库存与起批量"],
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
    items: ["主图、详情图、规格图与视频", "原始文件地址与本地归档", "销量、评价与复购线索", "上架和更新时间", "价格与规格历史", "抓取时间、方式与执行主体"],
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
    body: "标准商品单元与商品规格（SPU/SKU）与来源解耦，并派生 Ozon 等不同国家、语言和平台的类目、内容、图片、价格与刊登草稿。",
  },
];

const upstreamStateLanes = [
  ["选品项目", "草稿 → 已启用 → 已暂停 → 已归档；归档恢复统一回到已暂停，计划不得自动启用。"],
  ["选品运行", "待排队 → 运行中 → 已完成 / 部分成功 / 可重试失败 / 待人工接管 / 已取消；续跑新增一次执行尝试，不改写成功分片。"],
  ["机会信号", "保留：临时 / 已保存 / 回收站 / 已清理；展开：未执行 / 待排队 / 执行中 / 部分成功 / 已完成 / 可重试失败 / 待人工 / 已取消。"],
  ["商品结果", "业务分级：推荐 / 观察 / 淘汰；保留：临时 / 已保存 / 回收站 / 已清理；推送：未推送 / 推送中 / 已推送 / 部分失败。三组状态不得混用。"],
  ["采集任务", "待排队 / 采集中 / 待解析 / 待校对 / 已完成 / 部分成功 / 可重试失败 / 待人工接管 / 已取消；条目状态独立于批次。"],
];

const retentionRules = [
  ["正常结果期", "从运行完成时间起 7 天；保存后停止临时清理计时。"],
  ["回收站期", "第 7 天移入回收站，再保留 7 天；恢复后从恢复时间重新获得 7 天正常期。"],
  ["取消保存", "从取消保存时间起重新获得 7 天正常期，并保留保存/取消保存审计。"],
  ["第 14 天清理", "只清理允许重取的重载荷；永久保留强身份、版本、分级/评分/证据摘要、原因和清理墓碑。"],
  ["保留锁", "被审计、申诉、异常调查或下游引用的结果不得物理清理；解除最后一把锁后重新计算回收期。"],
  ["时间与比较", "统一使用协调世界时存储，按业务空间时区显示；已清理记录仍参与新增/消失和摘要比较，并明确标记重载荷已清理。"],
];

const upstreamPermissionRows = [
  ["查看项目、运行、结果与证据", "选品专员/负责人/管理员/只读观察者；其他岗位受控", "组织、业务空间、国家/站点、平台、项目、资源所有者"],
  ["创建、编辑、复制个人项目", "选品专员、负责人、管理员；其他岗位受控；只读观察者拒绝", "并发版本校验、业务版本、范围与费用额度"],
  ["发布团队模板或采集策略", "选品负责人或管理员", "职责分离、审核/灰度、并发修订与审计"],
  ["运行、取消、续跑与重试", "选品专员、负责人、管理员；其他岗位受控", "创建与实际执行时复核数据源授权、终端、配额和费用"],
  ["人工改判、保存、恢复与推送", "选品专员、负责人、管理员；商品/运营岗位受控", "逐对象归属、幂等键、影响数量和字段级审计"],
  ["导出结果", "负责人/管理员；其他岗位受控；只读观察者拒绝", "字段脱敏、数据范围、数量上限、短期地址；撤权后地址立即失效"],
];

const developerObjects = [
  ["SelectionProject / Version", "可保存复用的选品条件、权重、用户门禁、数据源、预算、权限和冻结版本"],
  ["SelectionRun / Attempt / Shard", "一次运行及其重试、分片、覆盖率、费用、取消和恢复边界"],
  ["OpportunitySignal", "类目、关键词、价格带、店铺或供应商机会；必须展开成具体商品结果后才可推送候选"],
  ["SelectionProductResult / Score", "具体市场商品结果、评分证据、规则版本、人工修正、门禁与决策历史"],
  ["CollectionTask", "一次单条、批量或策略采集的执行、配额、进度和失败摘要"],
  ["DiscoveryResult", "范围发现产生的轻量货源结果；必须展开详情成为来源商品后才可推送候选"],
  ["CaptureSnapshot", "原始证据、抓取上下文、内容哈希与解析器版本"],
  ["MarketResearchSnapshot", "关键词、类目、竞品样本、统计周期、来源与市场聚合指标"],
  ["KeywordOpportunity", "关键词同义词、趋势、价格带、机会分、订阅和候选关联"],
  ["SourceProduct / Variant", "可修订的来源商品、商品规格、价格、属性、媒体和履约事实"],
  ["Supplier / SourceSupplierRelation", "供应商事实及其与来源商品的关系；标准商品主备货源关系属于下游页面"],
  ["SourceChange", "价格、规格、库存、媒体或供应商变化的字段级差异与处置状态"],
  ["CandidateHandoff", "具体商品结果或来源商品显式推送候选时的幂等键、字段映射、逐项结果和审计"],
];

const featureTree = [
  {
    title: "选品项目与选品器",
    object: "选品项目 / 选品项目版本",
    children: [
      "项目库：新建、复制、模板、版本、权限、归档恢复、最近运行和定时设置",
      "目标范围：国家、平台、站点、店铺、类目、关键词、价格带、履约和货源范围",
      "选品器：十二种预设可单选/多选，条件、权重、分级阈值和缺失策略可编辑",
      "用户硬门禁：用户自行启用全部满足或任一满足规则；平台强制要求不混入选品门禁",
      "试算：正式运行前展示数据源、覆盖范围、预计数量、调用量、费用和不确定性",
    ],
    result: "用户保存并长期复用一套可解释、可运行的选品条件，而不是每次从空白筛选器开始。",
  },
  {
    title: "运行、机会信号与结果池",
    object: "选品运行 / 机会信号 / 选品商品结果",
    children: [
      "运行中心：排队、执行、部分成功、失败、取消、分片重试、断点续跑和费用审计",
      "机会信号：类目、关键词、价格带、店铺和供应商机会有独立字段与展开状态",
      "商品结果：只接收具体市场商品或来源商品，保留真实缩略图、证据、评分和规则版本",
      "决策：系统结论与人工改判分开保存，推荐/观察/淘汰均需显示原因",
      "版本比较：比较不同运行的新增、消失、价格、分级、证据和置信度变化",
    ],
    result: "每次选品运行都可追溯、可恢复、可比较，用户知道每件商品为何进入当前分级。",
  },
  {
    title: "货源采集与来源商品",
    object: "采集任务 / 来源商品 / 原始采集证据",
    children: [
      "指定商品：单链接或批量链接先预检、去重，再形成可修订来源商品",
      "范围发现：关键词、类目、整店、供应商和自动策略先形成轻量发现结果",
      "自有供应链：文件、接口、手工或 1688 关联均保留自有供给身份",
      "任务中心：进度、步骤、失败条目、验证码、限流、授权失效和人工接管统一可见",
      "三层真源：原始证据只追加；当前来源商品可编辑；标准商品与市场版本独立派生",
    ],
    result: "所有采集都进入含义明确的持久对象，不再产生无法判断去向的万能候选池。",
  },
  {
    title: "保留、清理与候选交接",
    object: "结果保留策略 / 候选商品交接",
    children: [
      "临时结果：运行完成后 7 天留在正常结果池，随后进入可恢复回收站",
      "第 14 天清理：只清理允许清理的重载荷，永久保留身份、评分摘要、证据摘要和墓碑",
      "保存结果：用户保存的结果和已推送候选不参与临时清理",
      "幂等交接：重复推送不重复创建候选；部分失败可逐件恢复",
      "字段转换：身份、来源、商品规格、素材、市场、评分、版本和审计无损进入候选商品",
    ],
    result: "用户可区分运行版本、恢复临时结果，并把确认保留的商品安全交给下游商品开发。",
  },
];

const selectionMethods = [
  ["类目机会", "平台类目树与类目统计", "商品/卖家数、集中度、价格带、趋势、新品与缺货", "输出值得进入、测试、观察或暂缓的类目机会；展开后才形成商品结果"],
  ["关键词需求", "目标语言关键词与搜索结果", "核心词、长尾词、排除词、需求、增长、广告与供需差", "输出带关键词证据的具体商品；缺少真实搜索量时显式标注代理指标"],
  ["热销复制与差异化", "热销商品、评论、内容与规格", "排名、增长、卖点、痛点、配置差异与内容质量", "输出可通过材质、规格、配件、包装、内容或价格形成差异的商品"],
  ["价格带空缺", "类目商品与价格分布", "价格区间、供给密度、需求、品牌集中、配置与利润", "输出需求存在但供给稀疏、配置断层或利润更合理的价格带商品"],
  ["新品与趋势", "7/30/90 天市场快照", "首次发现、上架、评论/排名/搜索增长、季节和事件", "区分短期热度与稳定趋势，给出立即测试、观察或避免追高结论"],
  ["差评痛点", "评论文本、评分与供应能力", "质量、尺寸、包装、配件、寿命、说明、功能和物流损坏", "输出痛点频率、严重度、可改良性及能够解决痛点的商品"],
  ["低竞争高需求", "关键词需求、结果与卖家统计", "需求、有效卖家、集中度、广告、内容质量和供应可得性", "需求与低竞争证据必须同时成立；商品少但无需求不能判为蓝海"],
  ["利润反推", "目标售价与完整成本参数", "净利额/率、广告、采购、汇率、佣金、物流、税费和退货准备", "反推出最大可接受采购价和货源范围；缺关键成本时进入观察"],
  ["物流友好型", "来源重量尺寸与线路规则", "重量、体积、易碎、液体、粉末、带电、温控、包装和退货", "输出适配线路的商品并标记待人工确认的物流属性"],
  ["供应商稳定性", "供应商经营与履约事实", "年限、类型、最小起订量、阶梯价、交期、代发、认证、响应和复购", "输出可持续供货且具有主备货源潜力的商品；核心字段缺失则补采集"],
  ["跨平台价差", "目标市场商品与 1688 来源", "售价、采购、图片/属性/规格相似、物流、卖家数和利润", "输出经过规格和成本校验的机会；图片相似不得直接确认同款"],
  ["店铺经营数据扩品", "获授权自有店铺经营数据", "曝光、点击、加购、订单、退货、缺货、关联购买和复购", "输出相邻款、替代款、配件、耗材或改良款；无授权或样本不足则不运行"],
];

const contractRows = [
  { id: "market-selection-011", page: "平台热销与趋势", capability: "查看平台热销、趋势、范围和数据可信度；把市场范围或具体商品加入选品项目。", object: "MarketSnapshot / TrendSignal", api: "/market-snapshots · /trend-signals · /selection-project-links", states: "快照、信号、交接状态", permissions: "市场数据范围、加入项目", recovery: "数据源超时或缺失时显示覆盖率、截止时间、代理指标和刷新入口。", acceptance: "场景 3、38", result: "可信市场范围或具体商品被版本化加入选品项目。" },
  { id: "market-selection-012", page: "关键词与类目机会", capability: "维护关键词、类目机会、版本和证据；把机会条件加入选品项目。", object: "KeywordOpportunity / CategoryOpportunity", api: "/keyword-opportunities · /category-opportunities · /selection-project-links", states: "机会、版本、交接状态", permissions: "关键词范围、加入项目", recovery: "无真实搜索量时标明代理口径；版本失效可重新采样但不覆盖历史。", acceptance: "场景 3、35、38", result: "可复用的机会条件与证据进入项目，而非伪造商品。" },
  { id: "market-selection-013", page: "竞品监控", capability: "监控竞品商品/店铺和变化证据；把具体商品加入选品项目。", object: "CompetitorMonitor / CompetitorEvent", api: "/competitor-monitors · /competitor-events · /selection-project-links", states: "监控、事件、交接状态", permissions: "竞品范围、加入项目", recovery: "失效链接、权限不足和数据波动均保留最后成功快照与重试原因。", acceptance: "场景 31、38", result: "竞品变化形成可追溯事件和明确项目输入。" },
  { id: "market-selection-014.projects", page: "选品项目库", capability: "新增、查询、编辑、复制、模板、版本、权限、启停、归档恢复和定时设置。", object: "SelectionProject", api: "/selection-projects · /versions · /permissions · /schedules", states: "项目生命周期、版本、并发修订", permissions: "项目查看/编辑、团队模板、计划管理", recovery: "并发版本冲突时展示字段差异；删除改为归档，历史运行仍绑定原版本。", acceptance: "场景 1、2、16、21、25、29、36", result: "团队可长期复用且不会被后续编辑改写的选品项目。" },
  { id: "market-selection-014.designer", page: "选品器", capability: "十二预设、默认配置、组合、条件、权重、用户硬门禁、试算和保存。", object: "SelectionProjectVersion", api: "/selection-presets · /condition-dictionary · /simulations", states: "草稿配置、已保存版本、试算结果", permissions: "项目编辑、付费试算额度", recovery: "条件冲突、数据不可得和预算超限在试算阶段阻止正式运行并给出修正项。", acceptance: "场景 1、21、22", result: "形成可单选/多选、可解释、可运行的冻结条件版本。" },
  { id: "market-selection-014.runs", page: "运行中心", capability: "创建、排队、执行、覆盖、取消、续跑、分片重试、费用和异常管理。", object: "SelectionRun", api: "/selection-runs · /attempts · /shards · /coverage", states: "运行状态、执行尝试与执行分片状态", permissions: "运行/取消/重试、数据源授权", recovery: "部分成功先展示成功分片；失败分片可幂等重试，取消不丢失已取得证据。", acceptance: "场景 3、4、17、19、25、27", result: "一次运行的覆盖、费用、结果和失败边界全部可追溯。" },
  { id: "market-selection-014.results", page: "机会信号与商品结果", capability: "机会/商品分栏、证据、评分、分级、保存、版本比较、导出、展开和推送。", object: "OpportunitySignal / SelectionProductResult", api: "/selection-runs/:id/signals · /results · /expansions · /decisions · /exports", states: "机会保留/展开、商品分级/保留/推送", permissions: "改判、保存、导出、展开、推送", recovery: "未展开信号不能推送；7+7 天保留、回收、恢复和清理墓碑均可见。", acceptance: "场景 5—10、15、22、28、32、35", result: "具体商品结果经用户显式幂等操作后才成为候选商品。" },
  { id: "market-selection-015", page: "准入与风险初筛", capability: "提供独立风险初筛与证据；允许跳过，不形成强制流水线。", object: "RiskCheck / RiskEvidence", api: "/risk-checks · /risk-evidence", states: "未执行、执行中、完成、待人工、失败", permissions: "启动检查、人工裁决", recovery: "外部数据不足时进入待人工；保留已完成证据并只重试失败检查。", acceptance: "场景 11、12、31、34", result: "用户取得可选的风险结论，不执行时明确显示未执行。" },
  { id: "source-hub-016", page: "单个 / 多链接采集", capability: "单个/多链接预检、采集、去重、逐项结果、接纳去向和恢复。", object: "CollectionTask / SourceProduct", api: "/collection-tasks · /collection-items · /source-products", states: "任务、条目、接纳状态", permissions: "创建采集、运行控制、结果接纳", recovery: "重复、限流、验证码、解析失败逐条显示；单条失败不终止整批，可重试或人工接管。", acceptance: "场景 14、17、26、33", result: "形成可修订来源商品；不直接创建候选或标准商品。" },
  { id: "source-hub-017", page: "关键词 / 类目采集", capability: "维护查询条件、候选预览、范围、版本、去重和运行历史。", object: "CollectionStrategy / DiscoveryResult", api: "/collection-strategies · /discovery-results · /source-products", states: "策略、运行、发现、详情状态", permissions: "来源范围、创建/运行策略", recovery: "翻页中断、无结果、重复和风控按分片恢复；历史范围版本不可变。", acceptance: "场景 26、27、29", result: "先形成轻量发现结果，用户展开后才生成来源商品。" },
  { id: "source-hub-018", page: "以图搜同款", capability: "图片查询、候选召回、分项相似证据、规格差异和人工确认。", object: "ImageQuery / SourceMatchCandidate", api: "/image-queries · /source-match-candidates · /match-decisions", states: "查询、候选匹配、人工决策", permissions: "发起图片查询、确认匹配", recovery: "只凭图片相似不得确认同款；失败召回可换图重试，冲突规格转人工。", acceptance: "场景 33、37", result: "输出可解释的货源候选和人工确认结论。" },
  { id: "source-hub-019", page: "整店 / 供应商采集", capability: "维护整店/供应商范围、商品发现、增量变化和详情采集。", object: "SupplierCollectionScope / DiscoveryResult", api: "/supplier-collection-scopes · /discovery-results · /source-products", states: "范围、运行、发现、变化状态", permissions: "供应商范围、运行控制", recovery: "店铺失效、分页中断或改版保留进度；仅重跑失败区间并记录变化。", acceptance: "场景 26、27、29", result: "形成供应商商品集合和可追溯增量变化。" },
  { id: "source-hub-020", page: "插件与执行终端", capability: "终端注册、授权、领取、心跳、回执、撤销和人工接管。", object: "ExecutionTerminal / TaskLease", api: "/execution-terminals · /task-leases", states: "在线、离线、撤销、租约过期", permissions: "终端管理、任务领取范围", recovery: "掉线或租约过期自动回收任务；登录失效和验证码交由人工，不保存浏览器 Cookie。", acceptance: "场景 17、26、27", result: "客户本机登录会话在授权范围内安全执行采集。" },
  { id: "source-hub-021", page: "智能条件采集", capability: "智能条件、样本预估、定时计划、预算/数量上限和运行效果。", object: "CollectionStrategy / Schedule", api: "/collection-strategies · /simulations · /schedules · /runs", states: "策略、试算、计划、运行状态", permissions: "规则编辑、计划启停、额度", recovery: "预算耗尽、风控、无结果或重复率过高触发熔断，可调整后从新版本恢复。", acceptance: "场景 25、26、27", result: "按冻结策略持续产出发现结果，不进行无边界爬取。" },
  { id: "source-hub-022", page: "采集策略", capability: "策略版本、比较、灰度、启停、克隆和职责分离。", object: "CollectionStrategyVersion", api: "/collection-strategies · /versions · /releases", states: "草稿、审核、灰度、启用、暂停、归档", permissions: "策略发布、职责分离", recovery: "发布冲突拒绝覆盖；回退创建新发布记录，历史任务仍绑定原版本。", acceptance: "场景 16、25、29", result: "规则变更可审计、可灰度、可回退且不改写历史运行。" },
  { id: "source-collection-tasks", page: "采集任务中心", capability: "统一查看全部采集任务、步骤、结果、快照、失败与人工接管。", object: "CollectionTask / CaptureSnapshot", api: "/collection-tasks · /steps · /artifacts · /exceptions", states: "任务与步骤状态", permissions: "查看、暂停、继续、取消、重试", recovery: "暂停/继续/取消/重试均幂等；失败项定位到来源、步骤和恢复动作。", acceptance: "场景 17、19、26、27", result: "协作者可从一个入口诊断和恢复所有真实采集任务。" },
  { id: "owned-product-import", page: "自有商品导入", capability: "文件、手工或接口导入、字段映射、预检、部分成功、错误修正和批次追溯。", object: "ImportBatch / OwnedSourceProduct", api: "/import-batches · /mappings · /rows · /owned-source-products", states: "批次、行校验、接纳状态", permissions: "导入、修正、接纳、受控撤销", recovery: "错误行隔离且不污染成功行；支持下载错误、修正重检和幂等续跑。", acceptance: "场景 15、16、19、26", result: "形成可追溯的自有来源商品，后续标准化由用户选择。" },
];

const businessRouteById: Record<string, string> = {
  "market-selection-011": "/workspace/capabilities/market-selection-011",
  "market-selection-012": "/workspace/capabilities/market-selection-012",
  "market-selection-013": "/workspace/capabilities/market-selection-013",
  "market-selection-014.projects": "/selection/projects",
  "market-selection-014.designer": "/selection/projects/:projectId/designer",
  "market-selection-014.runs": "/selection/runs",
  "market-selection-014.results": "/selection/results",
  "market-selection-015": "/workspace/capabilities/market-selection-015",
  "source-hub-016": CAPABILITY_CATALOG.find(({ id }) => id === "source-hub-016")?.route ?? "/sourcing/intake",
  "source-hub-017": "/workspace/capabilities/source-hub-017",
  "source-hub-018": "/workspace/capabilities/source-hub-018",
  "source-hub-019": "/workspace/capabilities/source-hub-019",
  "source-hub-020": CAPABILITY_CATALOG.find(({ id }) => id === "source-hub-020")?.route ?? "/sourcing/adapter",
  "source-hub-021": CAPABILITY_CATALOG.find(({ id }) => id === "source-hub-021")?.route ?? "/sourcing/rules",
  "source-hub-022": "/workspace/capabilities/source-hub-022",
  "source-collection-tasks": CAPABILITY_CATALOG.find(({ id }) => id === "source-collection-tasks")?.route ?? "/sourcing/tasks",
  "owned-product-import": CAPABILITY_CATALOG.find(({ id }) => id === "owned-product-import")?.route ?? "/imports",
};

const acceptance = [
  "单链接能获得带真实缩略图、商品规格、属性、价格、供应商和履约信息的来源商品。",
  "批量任务中单条失败不会中断整批，失败项可单独重试且不会重复创建商品。",
  "关键词、类目或店铺采集必须先经过可配置筛选，能解释商品为何入选或被排除。",
  "系统能识别重复商品与同款候选，给出置信度和证据；低置信度必须人工确认。",
  "采集完成后自动生成标准商品与商品规格、目标平台类目与属性建议；未经显式推送或获批规则不得创建下游对象。",
  "来源中文事实、俄语市场内容和新市场图片并排可对照，所有自动结果允许人工修订并保留版本。",
  "来源价格或规格变化只生成字段级差异与影响范围，不得静默覆盖标准商品。",
  "验证码、限流、登录失效、页面改版和解析不完整均有明确状态、日志、恢复入口和人工接管路径。",
  "任何任务都受组织、业务空间、角色、数据范围、并发和配额隔离，并留下审计记录。",
  "选品阶段的利润/风险门禁由用户选择；真正进入刊登预检或正式刊登阶段时，平台必填与合规要求仍不可绕过。",
  "市场机会页能追溯关键词、类目、竞品样本、统计周期、数据来源和指标计算口径。",
  "商品结果池以真实缩略图为主识别信息，并显示市场、利润先验、风险、完整度、入选原因和下一步动作。",
  "选品自动分、人工修正分和最终结论分别保存；规则变更不覆盖历史评分和测试决策。",
  "利润先验覆盖采购、包装、全程物流、平台费、广告、税费、退货准备与汇率情景；只有用户启用相应选品门禁时才影响结果分级。",
  "本页能读取下游小批量测试的关联状态、预算摘要、关键指标和复盘结论，并把结论转成待确认的选品规则建议；不能创建或维护完整实验。",
  "本页能读取下游商品刊登优化的关联商品、问题标签、前后指标和归因摘要，并把有效结论转成待确认的规则建议；不能创建或维护完整优化任务。",
];

export function OpsSourcingRequirementsPage() {
  return (
    <section className="gx-ops-requirements" aria-labelledby="ops-sourcing-title">
      <header className="gx-ops-requirements__hero" id="overview">
        <div>
          <div className="gx-ops-requirements__meta">
            <span>PRD-SELECTION-SOURCING-002</span>
            <span>产品真源</span>
            <span>开发契约</span>
            <span>非功能实现证明</span>
          </div>
          <p className="gx-ops-eyebrow"><PackageSearch size={15} /> 选品与货源 · 采集中心</p>
          <h1 id="ops-sourcing-title">选品与采集：完整产品与开发需求</h1>
          <p className="gx-ops-requirements__lead">
            本页定义如何保存可复用选品项目、组合十二种选品方法、运行并解释结果，再通过五类采集取得真实来源商品。
            系统交付的是指定范围内可追溯、可恢复、可比较的数据和决策，不虚假承诺两个平台绝对全量。
          </p>
        </div>
        <div className="gx-ops-requirements__summary" aria-label="需求摘要">
          <span><strong>12</strong> 种可运行选品预设</span>
          <span><strong>5</strong> 类采集入口</span>
          <span><strong>7+7</strong> 天临时结果周期</span>
          <span><strong>0</strong> 次静默覆盖</span>
        </div>
      </header>

      <div className="gx-ops-requirements__scope-note">
        <AlertTriangle aria-hidden="true" />
        <div><strong>本页是完整开发需求，不是业务能力已完成的证明</strong><p>页面、服务接口、持久化、状态机、权限和端到端验收全部通过后，对应官网入口才允许标为“已实现”。</p></div>
      </div>

      <OpsUnifiedProductFlowChange focus="discovery" />

      <StickyAnchorNavigation ariaLabel="页面目录" items={sourcingRequirementSections} />

      <main className="gx-ops-requirements__content">
        <OpsNavigationArchitectureRequirements />
        <section className="gx-ops-requirements__section" id="goal">
          <div className="gx-ops-requirements__section-heading"><CircleDot /><div><span>01 · 定位</span><h2>真实业务目标与边界</h2></div></div>
          <div className="gx-ops-requirements__two-column">
            <article className="gx-ops-requirements__panel gx-ops-requirements__panel--success">
              <h3>必须解决</h3>
              <ul><li>让运营快速获得符合条件的真实商品结果与来源事实，而非逐页复制。</li><li>自动识别商品、商品规格、属性、价格、履约和媒体，降低人工录入。</li><li>通过用户显式、幂等交接把值得长期保留的结果推送为候选商品。</li><li>持续发现价格、规格和供应商变化，支持有依据的运营决策。</li></ul>
            </article>
            <article className="gx-ops-requirements__panel gx-ops-requirements__panel--warning">
              <h3>明确不是</h3>
              <ul><li>不是只保存链接、标题和图片的简易导入器。</li><li>不是采集完成后要求用户重新手填全部俄语内容。</li><li>不是绕过平台登录、验证码、频控或知识产权限制的爬虫。</li><li>不是采到变化就直接覆盖标准商品和已审核市场版本。</li></ul>
            </article>
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="architecture">
          <div className="gx-ops-requirements__section-heading"><Route /><div><span>02 · 信息架构</span><h2>一级与二级功能入口</h2></div></div>
          <p className="gx-ops-requirements__section-intro">四个一级能力域共用项目、运行和来源上下文，但每个二级入口必须有独立对象、页面状态和完成标准，不能用一张万能表格换标题。</p>
          <div className="gx-ops-requirements__feature-tree" data-testid="selection-sourcing-feature-tree">
            {featureTree.map((branch, index) => <article key={branch.title}><div className="gx-ops-requirements__tree-index">0{index + 1}</div><div><span>{branch.object}</span><h3>{branch.title}</h3><ul>{branch.children.map((child) => <li key={child}><CheckCircle2 />{child}</li>)}</ul><footer><strong>最终交付结果</strong><p>{branch.result}</p></footer></div></article>)}
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="workflow">
          <div className="gx-ops-requirements__section-heading"><Workflow /><div><span>03 · 主链路</span><h2>从可复用选品方案到候选交接</h2></div></div>
          <div className="gx-ops-requirements__workflow" data-testid="selection-sourcing-flow">
            {workflowSteps.map(([number, title, body], index) => <article key={number}><b>{number}</b><h3>{title}</h3><p>{body}</p>{index < workflowSteps.length - 1 && <ArrowRight aria-hidden="true" />}</article>)}
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="methods">
          <div className="gx-ops-requirements__section-heading"><SlidersHorizontal /><div><span>04 · 选品器</span><h2>十二种可组合、可编辑、可运行的选品预设</h2></div></div>
          <p className="gx-ops-requirements__section-intro">预设必须自带默认数据范围、条件、权重、建议门禁和缺失策略；用户可单选、多选、修改或关闭。多预设默认取具体商品并集，也可选交集或至少命中用户指定数量的预设。</p>
          <div className="gx-ops-requirements__matrix-wrap" data-testid="selection-method-matrix">
            <table className="gx-ops-requirements__matrix gx-ops-requirements__matrix--wide"><thead><tr><th>预设</th><th>默认数据源</th><th>可编辑条件</th><th>最终必须产出</th></tr></thead><tbody>
              {selectionMethods.map(([name, source, conditions, result]) => <tr key={name}><th scope="row">{name}</th><td>{source}</td><td>{conditions}</td><td>{result}</td></tr>)}
            </tbody></table>
          </div>
          <div className="gx-ops-requirements__rule"><AlertTriangle /><div><strong>机会信号和范围发现都不能冒充商品</strong><p>市场机会必须按“机会信号 → 选品商品结果 → 候选商品”展开；货源范围发现必须按“采集发现结果 → 来源商品 → 候选商品”展开。两个轻量对象都不能直接生成候选商品。</p></div></div>
        </section>

        <section className="gx-ops-requirements__section" id="entrances">
          <div className="gx-ops-requirements__section-heading"><Link2 /><div><span>05 · 采集</span><h2>五类采集方式必须共用同一事实底座</h2></div></div>
          <div className="gx-ops-requirements__entrances" data-testid="collection-entrances">
            {collectionEntrances.map((item, index) => <article key={item.title}><span>入口 {String(index + 1).padStart(2, "0")}</span><h3>{item.title}</h3><dl><div><dt>输入</dt><dd>{item.trigger}</dd></div><div><dt>系统处理</dt><dd>{item.process}</dd></div><div><dt>产出</dt><dd>{item.result}</dd></div></dl></article>)}
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="selection">
          <div className="gx-ops-requirements__section-heading"><TrendingUp /><div><span>06 · 经营</span><h2>选品能力必须形成经营闭环</h2></div></div>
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
          <div className="gx-ops-requirements__section-heading"><Database /><div><span>07 · 数据域</span><h2>采集数据必须覆盖市场、经营与供应端</h2></div></div>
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
          <div className="gx-ops-requirements__section-heading"><Database /><div><span>08 · 字段契约</span><h2>完整覆盖项目、运行、结果、交接与货源事实</h2></div></div>
          <div className="gx-ops-requirements__field-grid">
            {fieldGroups.map((group) => <article key={group.title}><h3>{group.title}</h3><ul>{group.items.map((item) => <li key={item}><CheckCircle2 />{item}</li>)}</ul></article>)}
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="automation">
          <div className="gx-ops-requirements__section-heading"><Bot /><div><span>09 · 自动化边界</span><h2>安全预处理自动执行，下游加工只建议或按授权启动</h2></div></div>
          <div className="gx-ops-requirements__automation-grid">
            <article><Filter /><h3>解析、清洗与置信度</h3><p>统一单位与数值，拆分标准商品单元与商品规格，识别销售属性、重量尺寸和价格口径；每个推断字段都保留来源与置信度。</p></article>
            <article><PackageSearch /><h3>去重与同款识别</h3><p>结合来源标识、标题、属性、图片指纹和型号识别重复与同款；只给建议，不在证据不足时强行合并。</p></article>
            <article><Store /><h3>候选与标准商品建议</h3><p>可计算候选交接、标准商品单元、商品规格和主备货源建议，但必须由用户显式推送或由已获批自动化规则启动；不得自动写入。</p></article>
            <article><Braces /><h3>类目与属性建议</h3><p>可以基于来源事实给出目标平台类目和属性建议；只有候选/标准商品存在后，用户才可在下游入口确认并保存。</p></article>
            <article><Bot /><h3>目标市场内容任务</h3><p>采集页只显示“可启动”的建议与输入完整度，不自动创建付费任务；用户进入候选页选择后才生成可编辑内容版本。</p></article>
            <article><Image /><h3>目标市场图片任务</h3><p>来源媒体先归档并保留授权线索；生成图片是独立可选任务，必须复核权限与额度，失败不改变来源商品。</p></article>
          </div>
          <div className="gx-ops-requirements__rule"><AlertTriangle /><div><strong>轻量结果不会直接创建候选商品、标准商品或人工智能任务</strong><p>仅允许两条交接链：“机会信号 → 选品商品结果 → 候选商品”，以及“采集发现结果 → 来源商品 → 候选商品”。推送必须由用户显式幂等操作或已批准自动化规则触发，后续工具仍保持独立状态。</p></div></div>
        </section>

        <section className="gx-ops-requirements__section" id="rules">
          <div className="gx-ops-requirements__section-heading"><SlidersHorizontal /><div><span>10 · 策略</span><h2>指标、权重、门禁和采集条件必须可配置</h2></div></div>
          <div className="gx-ops-requirements__rules-layout">
            <article>
              <h3>市场机会规则</h3>
              <p>供需指数以搜索量和在售供给量为基础；综合机会由市场容量、竞争难度、利润潜力和风险共同构成。所有指标先统一周期与统计口径。</p>
              <dl><div><dt>机会维度</dt><dd>市场容量 30% · 反向竞争 25% · 利润潜力 30% · 反向风险 15%</dd></div><div><dt>结果分层</dt><dd>高潜力 · 可测试 · 观察 · 暂缓</dd></div></dl>
            </article>
            <article>
              <h3>商品结果评分规则</h3>
              <p>八维评分仅作为可解释决策辅助；缺少关键事实时显示数据不足，不允许以默认分数制造精确结论。</p>
              <dl><div><dt>核心权重</dt><dd>市场需求 20% · 竞争 15% · 利润 20% · 物流 10% · 退货 10% · 合规 10% · 差异化 10% · 供应稳定 5%</dd></div><div><dt>强制要求</dt><dd>自动计算分与人工修正分必须分开显示</dd></div></dl>
            </article>
            <article>
              <h3>用户启用的选品门禁</h3>
              <p>利润、物流和风险条件只有在用户为当前项目启用后才参与推荐/观察/淘汰；它们不强制候选商品执行利润或合规工具。</p>
              <dl><div><dt>可选输入</dt><dd>售价、汇率、采购、包装、物流、平台费、广告、税费和退货准备</dd></div><div><dt>边界</dt><dd>选品门禁只影响本次结果分级；真正进入刊登预检或正式刊登时仍执行平台不可绕过要求</dd></div></dl>
            </article>
          </div>
          <div className="gx-ops-requirements__filter-panel">
            <div><Search /><div><strong>采集任务筛选条件</strong><p>创建任务时必须明确范围、成本和停止边界，禁止无条件全量抓取。</p></div></div>
            <ul>{collectionFilters.map((item) => <li key={item}>{item}</li>)}</ul>
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="model">
          <div className="gx-ops-requirements__section-heading"><Layers3 /><div><span>11 · 真源</span><h2>证据、来源业务对象与运营版本严格分层</h2></div></div>
          <div className="gx-ops-requirements__layers">
            {dataLayers.map(({ icon: Icon, title, badge, body }) => <article key={title}><Icon /><span>{badge}</span><h3>{title}</h3><p>{body}</p></article>)}
          </div>
          <div className="gx-ops-requirements__rule"><AlertTriangle /><div><strong>不得静默覆盖标准商品</strong><p>任何价格、库存、规格、属性或图片变化都生成字段级差异、影响商品与建议动作；由规则或人工确认后创建新版本。</p></div></div>
        </section>

        <section className="gx-ops-requirements__section" id="ui">
          <div className="gx-ops-requirements__section-heading"><ListChecks /><div><span>12 · 交互</span><h2>协作者要实现的页面结构</h2></div></div>
          <div className="gx-ops-requirements__ui-grid">
            <article><h3>采集中心首页</h3><p>顶部显示单链接、批量链接、范围发现、自动策略、自有导入五个主动作；下方显示任务、异常、配额与最近变化。</p></article>
            <article><h3>选品项目与选品器</h3><p>项目库负责复用、版本和计划；选品器负责十二预设、条件、权重、门禁、覆盖试算和运行确认。</p></article>
            <article><h3>机会信号与商品结果</h3><p>两个页签承载不同对象；结果以真实缩略图、来源、评分、分级、证据、保留状态和候选交接为核心。</p></article>
            <article><h3>任务中心</h3><p>支持筛选、暂停、继续、取消、失败重试和人工接管；批次可展开到单商品，展示进度和机器可读错误码。</p></article>
            <article><h3>来源商品详情</h3><p>固定展示原始证据、可修订当前来源、商品规格、供应商、媒体和变化历史；候选与标准商品只显示关联摘要及跨页入口。</p></article>
            <article><h3>保留与候选交接</h3><p>结果页展示保存、回收站、恢复、到期时间和保留锁；批量推送预览数量、重复关系、逐件结果与恢复动作。</p></article>
          </div>
          <h3 className="gx-ops-requirements__subheading">正交状态模型</h3>
          <div className="gx-ops-requirements__state-lanes">{upstreamStateLanes.map(([lane, value]) => <article key={lane}><h3>{lane}</h3><p>{value}</p></article>)}</div>
          <h3 className="gx-ops-requirements__subheading">7+7 天保留与安全清理</h3>
          <div className="gx-ops-requirements__field-grid gx-ops-requirements__field-grid--two">{retentionRules.map(([title, body]) => <article key={title}><h3>{title}</h3><p>{body}</p></article>)}</div>
        </section>

        <section className="gx-ops-requirements__section" id="engineering">
          <div className="gx-ops-requirements__section-heading"><ShieldCheck /><div><span>13 · 工程</span><h2>本页核心业务对象与不可妥协的约束</h2></div></div>
          <div className="gx-ops-requirements__object-table" role="table" aria-label="核心业务对象">
            {developerObjects.map(([name, description]) => <div role="row" key={name}><code role="cell">{name}</code><p role="cell">{description}</p></div>)}
          </div>
          <h3 className="gx-ops-requirements__subheading">角色、动作与数据范围</h3>
          <div className="gx-ops-requirements__matrix-wrap"><table className="gx-ops-requirements__matrix"><thead><tr><th>动作</th><th>默认授权</th><th>强制控制</th></tr></thead><tbody>{upstreamPermissionRows.map(([action, roles, control]) => <tr key={action}><th scope="row">{action}</th><td>{roles}</td><td>{control}</td></tr>)}</tbody></table></div>
          <div className="gx-ops-requirements__constraints">
            <p><strong>隔离：</strong>所有对象必须包含组织和业务空间归属，查询、任务与媒体存储不得跨租户。</p>
            <p><strong>幂等：</strong>相同来源、同一任务重试不得重复建档；批量导入需提供幂等键与冲突结果。</p>
            <p><strong>韧性：</strong>第三方限流、超时、验证码、登录失效和页面改版必须可观察、可恢复、可人工接管。</p>
            <p><strong>合规：</strong>凭证加密、最小权限、速率与预算上限、审计日志、删除与媒体授权边界缺一不可。</p>
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="contracts">
          <div className="gx-ops-requirements__section-heading"><ClipboardCheck /><div><span>14 · 交付</span><h2>入口、对象与最终交付矩阵</h2></div></div>
          <p className="gx-ops-requirements__section-intro">路由存在或页面能打开不代表功能完成。每个入口必须同时具备独立对象、服务接口、持久化、状态、权限、异常恢复和验收结果。</p>
          <div className="gx-ops-requirements__matrix-wrap">
            <table className="gx-ops-requirements__matrix gx-ops-requirements__matrix--contract"><thead><tr><th>稳定入口 ID</th><th>页面/二级入口</th><th>正式业务路由后缀</th><th>必须完整实现的能力</th><th>核心对象</th><th>接口资源族</th><th>关键状态</th><th>关键权限</th><th>异常与恢复</th><th>对应验收场景</th><th>完成后的最终结果</th></tr></thead><tbody>
              {contractRows.map((row) => <tr key={row.id}><th scope="row"><code>{row.id}</code></th><td>{row.page}</td><td><code>{businessRouteById[row.id]}</code></td><td>{row.capability}</td><td><code>{row.object}</code></td><td><code>{row.api}</code></td><td>{row.states}</td><td>{row.permissions}</td><td>{row.recovery}</td><td><OpsScenarioReferences spec={row.acceptance} /></td><td>{row.result}</td></tr>)}
            </tbody></table>
          </div>
          <h3 className="gx-ops-requirements__subheading">落地优先级</h3>
          <div className="gx-ops-requirements__priority-list">
            {rolloutPriorities.map(([title, body], index) => <article key={title}><span>{String(index + 1).padStart(2, "0")}</span><div><h3>{title}</h3><p>{body}</p></div></article>)}
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="acceptance">
          <div className="gx-ops-requirements__section-heading"><CheckCircle2 /><div><span>15 · 完成定义</span><h2>完成标准与验收场景</h2></div></div>
          <ol className="gx-ops-requirements__acceptance">
            {acceptance.map((item, index) => <li key={item}><span>{String(index + 1).padStart(2, "0")}</span><p>{item}</p></li>)}
          </ol>
          <OpsRequirementScenarioCatalog />
          <footer className="gx-ops-requirements__footer-note">
            <strong>光序的核心竞争力</strong>
            <p>不是“也能采集”，而是把多来源事实自动转化为可审核、可批量、可恢复、可持续同步的多市场商品生产线；人工专注处理例外和决策。</p>
            <a className="gx-ops-requirements__page-link" href="/ops/product-requirements/candidate-products">继续阅读候选商品与标准商品需求<ArrowRight size={16} /></a>
          </footer>
        </section>
      </main>
    </section>
  );
}
