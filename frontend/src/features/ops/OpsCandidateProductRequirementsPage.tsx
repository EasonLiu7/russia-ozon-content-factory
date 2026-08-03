import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Boxes,
  CheckCircle2,
  CircleDot,
  ClipboardCheck,
  Database,
  FilePenLine,
  GitCompareArrows,
  Layers3,
  ListChecks,
  PackageCheck,
  Route,
  ShieldCheck,
  Sparkles,
  Tags,
  Workflow,
} from "lucide-react";
import { StickyAnchorNavigation } from "@/shared/components/StickyAnchorNavigation";
import { OpsDeliveryContractCards } from "./OpsDeliveryContractCards";
import { OpsNavigationArchitectureRequirements } from "./OpsNavigationArchitectureRequirements";
import { OpsRequirementScenarioCatalog } from "./OpsRequirementScenarioCatalog";
import { OpsUnifiedProductFlowChange } from "./OpsUnifiedProductFlowChange";

const candidateRequirementSections = [
  { id: "navigation-architecture", label: "官网信息架构" },
  { id: "candidate-flow", label: "主链路" },
  { id: "candidate-tree", label: "功能树" },
  { id: "candidate-page", label: "候选页面" },
  { id: "candidate-data", label: "字段" },
  { id: "candidate-tools", label: "可选工具" },
  { id: "master-editor", label: "标准商品" },
  { id: "candidate-to-master", label: "转换契约" },
  { id: "candidate-state", label: "状态权限" },
  { id: "candidate-contract", label: "开发矩阵" },
  { id: "candidate-acceptance", label: "完成标准" },
] as const;

const featureTree = [
  {
    title: "候选商品工作区",
    object: "候选商品",
    children: [
      "候选列表：缩略图、内部名称、来源、目标市场、负责人、状态和完整度",
      "筛选与视图：状态、类目、来源、平台、负责人、标签、风险和任务状态",
      "批量动作：分派、标签、保存观察、淘汰、归档、合并、关联标准商品",
      "来源追溯：展示选品项目、运行版本、采集任务、原始证据和入选理由",
    ],
    result: "用户获得长期保存、可检索、可分派的商品开发对象，而不是一次性结果。",
  },
  {
    title: "商品编辑、版本与合并",
    object: "候选商品版本 / 候选商品关系",
    children: [
      "商品编辑器：基础信息、商品规格（SKU）、属性、图片、包装、价格和目标市场均可人工修改",
      "来源对照：当前编辑值与来源事实并排，标记自动、人工、估算和缺失值",
      "版本控制：自动保存草稿、字段级差异、乐观锁、历史恢复和变更原因",
      "重复治理：强身份去重；相似商品只建立待确认关系；合并支持主记录和冲突裁决",
    ],
    result: "任何编辑、恢复或合并都有版本和审计，不静默覆盖来源、同事或下游数据。",
  },
  {
    title: "可选加工能力",
    object: "候选商品加工任务",
    children: [
      "目标市场竞品分析：价格带、卖点、评论痛点、内容差距与证据可信度",
      "1688 货源匹配：主货源、备用货源、商品规格差异、供应稳定和匹配置信度",
      "利润与风险：多情景测算、物流适配、合规初筛和人工裁决",
      "人工智能内容与图片：本地化标题、卖点、描述和市场图片；失败可恢复且结果可编辑",
    ],
    result: "用户可以任意选择和并行运行工具；未运行显示“未执行”，不形成固定流水线。",
  },
  {
    title: "标准商品主数据",
    object: "标准商品 / 标准商品规格",
    children: [
      "标准商品单元（SPU）：内部名称、品牌、类目、商品类型、核心属性和生命周期",
      "商品规格（SKU）：销售属性、规格组合、条码、重量尺寸、包装和成本口径",
      "货源关系：一个商品规格可绑定主货源和多个备用货源，关系独立版本化",
      "市场意向：同一标准商品可派生多个国家、平台、语言和店铺版本，互不覆盖",
    ],
    result: "形成平台无关的标准商品草稿，并把各市场版本交给后续类目、内容、定价和刊登链路。",
  },
];

const flowSteps = [
  ["01", "结果推送", "从商品结果、来源商品或人工创建进入；冻结来源和转换版本"],
  ["02", "候选建档", "按强身份幂等创建，保留缩略图、商品规格、证据、评分和审计"],
  ["03", "人工加工", "编辑、分派、合并，并按需并行运行竞品、货源、利润、合规和人工智能（AI）工具"],
  ["04", "标准商品主数据", "选择字段来源、解决冲突，生成平台无关且可继续修订的标准商品单元与商品规格草稿"],
  ["05", "市场版本交接", "按国家/平台派生类目、属性、内容、图片、价格和刊登准备任务"],
];

const candidatePageAreas = [
  ["顶部经营摘要", "候选总数、待处理、异常、已关联标准商品、任务失败和负责人负载；指标可点击筛选。"],
  ["高密度商品列表", "真实缩略图固定在首列；显示名称、来源、目标市场、类目、商品规格、完整度、状态、负责人、任务和最近变化。"],
  ["筛选与保存视图", "支持组合筛选、列配置、排序、个人/团队保存视图和批量选择；刷新后保留用户视图。"],
  ["宽抽屉或详情页", "基础信息、商品规格、素材、来源与证据、市场意向、任务、版本和审计分区；不把完整表单挤在列表右侧。"],
  ["任务与异常区", "每种可选工具独立显示未执行、排队、运行、完成、部分成功、可重试失败、待人工和取消。"],
  ["操作保护", "批量合并、归档和生成标准商品先展示目标数量与影响；冲突、无权限、费用不足和并发覆盖给出恢复动作。"],
];

const candidateFields = [
  ["身份与归属", "候选商品内部标识、组织、业务空间、负责人、标签、创建来源、首次/最近发现", "组织与业务空间必填；负责人可待分派", "内部唯一标识永不因外部变化替换；归属不可跨组织迁移"],
  ["商品识别", "真实缩略图、内部名称、原语言标题、品牌、型号、类目建议、商品指纹", "内部名称必填；缩略图缺失必须保存原因", "原始标题只读引用；人工名称优先，新建议进入差异队列"],
  ["来源关系", "结果/运行/采集任务、来源平台、商品与店铺标识、链接、证据版本、主备货源", "至少一个具体商品强身份或人工来源记录", "新运行只追加证据；相似对象只建立待确认的疑似同款关系"],
  ["商品规格与包装", "规格组合、来源规格、价格阶梯、最小起订量、库存、重量、尺寸、包装和物流属性", "候选可暂缺完整规格；转标准商品至少一个规格或默认规格", "原值、规范值、单位字典、公式和置信度并存；人工修订优先"],
  ["市场与经营", "候选商品市场意向、竞品摘要、评分、推荐等级、利润摘要、风险和数据可信度", "至少一个市场意向或明确“暂未指定”", "新增市场意向，不复制候选；轻量摘要不冒充深度任务完成"],
  ["版本与审计", "当前版本、并发版本标记、字段来源、自动/人工值、变更原因、合并墓碑和下游引用", "每次写入必须携带版本标记和操作者", "冲突返回字段差异；恢复创建新版本，不改写历史"],
];

const candidateToMasterRules = [
  ["最低生成条件", "明确商品身份、内部名称、至少一个商品规格或默认商品规格、至少一条来源/选品记录、组织/业务空间，以及目标市场或明确“暂未指定”。"],
  ["用户选择", "允许新建标准商品草稿、关联已有标准商品、把候选拆成多个标准商品，或暂不处理；任何关系变化都是显式动作。"],
  ["字段转换", "候选人工确认值优先，其次已采用建议、最新建议和原始来源；字段必须保存来源、转换规则、置信度与采用主体。"],
  ["商品规格生成", "按销售属性生成稳定组合；重复组合、非法单位、空规格轴和已有下游引用必须在后端校验并返回字段级错误。"],
  ["关系与幂等", "同一候选和目标意图重复提交返回同一草稿或关系；改绑、拆分和合并保留关系历史、原因、操作者与下游影响。"],
  ["并发与恢复", "使用并发版本标记和乐观锁；冲突时显示候选值、标准商品值和提交值，支持刷新、逐字段裁决或另存草稿，不采用最后写入者覆盖。"],
];

const candidateToMasterActions = [
  ["预检转换", "POST /candidate-products/{candidate_id}/master-conversion-previews", "只校验最低条件、重复候选、字段映射、商品规格冲突和下游影响，不产生标准商品或关系。", "返回预检编号、字段级警告/错误、建议目标和可执行动作。"],
  ["新建标准商品草稿", "POST /candidate-products/{candidate_id}/master-conversions · action=CREATE_DRAFT", "在单事务中冻结候选版本、创建标准商品及标准商品规格草稿并建立“已创建草稿”关系。", "相同幂等键返回既有转换编号、草稿和关系，不重复建档。"],
  ["关联已有标准商品", "POST /candidate-products/{candidate_id}/master-conversions · action=LINK_EXISTING", "校验目标商品、组织、字段冲突和权限后建立“已关联”关系，不复制标准商品。", "重复提交返回既有关系；目标不存在、跨组织或冲突时返回字段级错误。"],
  ["拆成多个标准商品", "POST /candidate-products/{candidate_id}/master-conversions · action=SPLIT_CREATE", "请求必须提交商品规格和字段分组方案；每组分别创建草稿并保存到同一转换记录下的多条关系。", "任一组失败则事务不落地；幂等重放返回原分组草稿和关系集合。"],
  ["改绑标准商品", "PATCH /candidate-products/{candidate_id}/master-relations/{relation_id}", "携带并发版本校验、目标标准商品编号、原因和下游影响确认；旧关系写入历史。", "冲突返回最新版本标记和差异；成功返回新的“已关联”关系及受影响对象。"],
  ["解除关系", "POST /candidate-products/{candidate_id}/master-relations/{relation_id}/detach", "逻辑解除而非物理删除；要求原因、并发版本校验和下游引用检查，状态变为“已解除”。", "重复调用返回既有“已解除”结果；存在不可迁移引用时拒绝并返回处置清单。"],
];

const candidateToMasterFields = [
  ["内部身份", "创建新的标准商品编号；保留候选商品编号和全部入选证据引用", "必填；不可用外部标识替代", "外部变化不重建标准商品身份"],
  ["标准商品单元基础", "内部名称、品牌/无品牌、商品类型、内部类目、负责人和标签", "内部名称必填，其余缺失需显式原因", "人工确认值优先；新建议只生成差异"],
  ["商品规格", "候选规范化规格生成标准商品规格，并保存来源规格映射", "至少一个规格或默认规格", "规格冲突转人工；不得静默合并已有规格"],
  ["属性与计量", "原值、规范值、单位、字典版本、公式和置信度一起转换", "关键单位可缺失但必须标原因", "无法安全转换时保留原值，不猜测落库"],
  ["媒体", "复制已持久化素材引用、来源、哈希、授权状态和人工主图选择", "允许缺图草稿，但必须标记不完整", "新素材追加版本，不覆盖人工选择"],
  ["货源", "建立候选商品、来源商品与标准商品规格之间的货源关系", "可暂时无确认货源", "主/备选择需人工或获批规则，来源变化只生成差异"],
  ["市场意向", "复制候选商品市场意向引用或明确暂未指定", "二选一必填", "每个国家/平台版本独立，不复制整份标准商品"],
  ["审计与版本", "冻结候选版本、转换映射版本、幂等键、操作者和关系历史", "全部必填", "恢复和改绑创建新版本，旧关系继续可追溯"],
];

const optionalTools = [
  ["竞品分析", "市场商品、价格、评论与内容证据", "竞品集合、差异化方向、证据覆盖和可信度", "未执行不得冒充无风险"],
  ["1688 货源匹配", "候选商品图文、属性和商品规格", "主/备货源建议、规格冲突、分项相似度和人工确认", "仅图片相似不得确认同款"],
  ["利润测算", "售价、采购、汇率、费率、包装、物流、广告和退货准备", "乐观/基准/悲观成本与利润、缺失项和可编辑假设", "缺失关键成本时不能输出伪精确利润"],
  ["合规初筛", "目标市场、类目、材质、品牌、证书和敏感属性", "风险项、证据、建议动作和人工裁决", "选品阶段可跳过；真实刊登规则不可绕过"],
  ["人工智能内容", "来源事实、目标语言、类目规则和差异化策略", "可对照、可编辑、可版本化的标题、卖点和描述", "超时、余额不足、失败可恢复"],
  ["人工智能图片", "来源图片、品牌/禁用规则和市场模板", "候选图、生成参数、选择结果、审核和素材版权记录", "不覆盖原图；失败不阻塞人工上传"],
];

const masterEditorAreas = [
  ["标准商品单元基础", "内部规范名称、品牌/无品牌、商品类型、内部类目、生命周期、负责人和标签"],
  ["商品规格矩阵", "销售属性组合、内部商品规格编码、条码、状态、默认货源、采购单位和成本单位"],
  ["属性与规格", "材质、型号、功能、适用人群、尺寸、净重/毛重、危险属性及字段来源"],
  ["媒体资产", "主图、细节图、商品规格图、视频、版权/授权、来源与各市场可用范围"],
  ["包装与计量", "单品/内盒/外箱尺寸重量、装箱数、包装材料、体积重规则和单位换算"],
  ["货源关系", "主货源、备用货源、供应商、来源商品规格映射、最小起订量（MOQ）、交期、质量和差异记录"],
  ["市场意向", "国家、平台、站点、目标店铺、优先级、负责人和各市场加工状态"],
  ["版本与发布边界", "草稿、冻结、过期、归档；上游变化只标记影响，不自动改写已冻结市场版本"],
];

const stateLanes = [
  ["候选生命周期", "候选生命周期：有效、已归档、已合并；归档可恢复，合并后只保留墓碑和主记录引用"],
  ["业务处置", "业务处置：未决定、已优先、观察、已淘汰；人工改判创建新版本并记录原因"],
  ["任务状态", "未开始、排队中、运行中、部分完成、已完成、失败可重试、需要人工处理、已取消"],
  ["标准商品关系", "标准商品关系：无关联、已创建草稿、已关联、已解除；当前关系与关系历史分开保存"],
  ["市场意向", "市场意向按国家/平台独立维护：待配置、加工中、待审核、已冻结、已过期、已交接"],
];

const permissionRows = [
  ["查看候选与来源证据", "candidate.read、evidence.read", "组织、业务空间、国家/平台、项目和负责人数据范围"],
  ["编辑、分派和人工改判", "candidate.write、candidate.assign、candidate.decision.write", "后端校验能力、数据范围、并发版本标记和字段级审计"],
  ["合并、归档与受控拆分", "candidate.merge、candidate.archive、candidate.split", "显示下游引用；存在不可安全迁移引用时禁止直接撤销"],
  ["启动付费或第三方任务", "ai.execute 或 integration.execute，并具备资源额度", "创建和真正执行时都复核授权、配额与费用"],
  ["新建、关联、拆分或改绑标准商品", "product.master.write、product.relation.write", "允许跳过可选任务，但必须校验最低身份、并发版本、幂等键和关系影响"],
  ["导出与批量操作", "candidate.export、candidate.batch", "字段脱敏、数量上限、短期下载地址和完整审计"],
  ["只读观察", "candidate.read（只读能力集合）", "只允许查看获授权项目、结果、候选和证据；拒绝运行、编辑、保存、推送、改判、导出和启动任务"],
];

const contractRows = [
  { id: "product-hub-033", samePageSection: "候选商品工作区", page: "候选商品工作区", capability: "完整候选信息、真实缩略图、版本、分派、合并、市场意向、可选任务和标准商品关系。", object: "CandidateProduct / CandidateMarketIntent", api: "/candidate-products · /versions · /relations · /tasks", states: "生命周期、业务处置、标准关系、各工具状态", permissions: "candidate.read/write/merge、product.master.write，并受数据范围和资源额度约束", recovery: "幂等推送、疑似重复人工裁决、批量部分失败、并发版本冲突和撤权后任务停止。", acceptance: "场景 10—16、23、24、30、31、33", result: "形成长期可维护、可自由加工并可关联标准商品的候选资产。" },
  { id: "product-hub-033", samePageSection: "认领与标准化", page: "商品认领与标准化", capability: "统一待认领队列、来源对照、查重、单位与规格标准化，新建、关联、合并或拒绝。", object: "ProductClaim / Normalization", api: "/product-claims · /normalizations · /duplicate-cases", states: "待认领、处理中、冲突、已认领、已拒绝", permissions: "product.intake.write，并受组织、业务空间和商品范围约束", recovery: "缺关键身份、规格或单位时阻止认领完成；冲突可逐字段裁决，拒绝可审计恢复。", acceptance: "场景 11、13、14、16、19、23、30", result: "候选商品在不破坏来源证据的前提下，新建或关联标准商品单元与商品规格。" },
  { id: "product-hub-032", page: "商品工作台", route: "/products/master", capability: "标准商品单元和商品规格列表、详情、规格矩阵、属性、媒体、包装、货源、版本、批量工作区和生命周期。", object: "MasterProduct / MasterVariant", api: "/master-products · /variants · /versions · /lifecycle", states: "草稿、审核中、已冻结、停用、归档；版本与生命周期正交", permissions: "product.master.read/write/lifecycle，并受组织、业务空间和商品数据范围约束", recovery: "并发冲突返回差异；有下游引用的商品规格禁止删除，改为受控停用或新版本。", acceptance: "场景 11、13、14、16、19、23、24、30", result: "形成可刷新恢复、平台无关且完整可审计的企业商品主数据。" },
  { id: "product-hub-035", page: "货源配对", route: "/products/sources", capability: "按标准商品规格维护一个主货源、多个有序备用货源、规格换算、最小起订量、优先级、有效期和切换模拟。", object: "SourceBinding / ProductSourceRelation", api: "/master-products/:id/sources · /source-differences · /switch-simulations", states: "待验证、有效、暂停、失效；主备关系版本", permissions: "product.source.read/write/switch，并受供应商、仓库和商品范围约束", recovery: "来源价格、库存、规格变化只生成差异；切换前展示成本、库存、利润和下游影响。", acceptance: "场景 13、14、16、19", result: "每个标准商品规格拥有可校验、可切换、可追溯的主备货源。" },
  { id: "product-hub-036", page: "类目与属性", route: "/products/mappings", capability: "搜索真实平台类目树，维护标准商品单元与商品规格的属性映射、单位和枚举，显示必填属性、条件属性及字段级校验。", object: "Category / AttributeMapping", api: "/platform-categories · /attribute-definitions · /product-mappings · /validations", states: "未映射、部分映射、待确认、有效、失效", permissions: "product.mapping.read/write，并受平台、站点与商品范围约束", recovery: "平台类目版本变化生成差异和过期提示；缺必填属性阻止进入刊登准备但不阻止标准草稿。", acceptance: "场景 13、14、16、18、19", result: "标准商品获得带版本的目标平台类目和属性映射。" },
  { id: "product-hub-040", page: "商品质检与生命周期", route: "/products/quality", capability: "检查身份、货源、属性、包装、内容、合规、定价和平台适配；定位字段、规则、证据和修复入口。", object: "QualityCheck / Lifecycle", api: "/quality-checks · /issues · /rechecks · /lifecycle-transitions", states: "错误/警告/提示；待整改、待复检、已通过、已冻结、已过期", permissions: "product.quality.review、product.lifecycle.transition，两个能力可分离配置", recovery: "复检不删除历史；冻结后上游变化生成新问题或过期标记，非法迁移被后端拒绝。", acceptance: "场景 14、15、16、18、19", result: "商品质量问题可定位、可整改、可复检并真实控制下游状态。" },
  { id: "content-ai-042", page: "多语言文案", route: "/content/drafts", capability: "基于已审核事实、类目规则和店铺风格生成/翻译标题、卖点、描述和搜索词，并支持人工编辑、审核、回退。", object: "TextAsset / Localization", api: "/content-jobs · /text-assets · /versions · /reviews", states: "未执行、排队、生成中、部分成功、待审核、已冻结、可重试失败", permissions: "内容运营；付费调用与审核分离", recovery: "超时、余额不足、限流或供应商失败保留已完成产物，只重试失败步骤或人工接管。", acceptance: "场景 12—14、17、19、31", result: "形成与来源事实可对照、可编辑、可版本化的目标语言内容。" },
  { id: "content-ai-044", page: "人工智能图片工坊", route: "/content/images", capability: "按商品规格、平台和模板批量生成、编辑、质检、计费、重试和人工审核主图、场景图、卖点图和尺寸图。", object: "ImageAsset / GenerationJob", api: "/image-jobs · /image-assets · /quality-checks · /reviews", states: "未执行、排队、生成中、部分成功、待审核、已冻结、可重试失败", permissions: "视觉内容；素材范围、付费额度与审核权限", recovery: "不覆盖原图；超时、余额不足、内容审核或串图时保留血缘和成功结果，支持人工上传。", acceptance: "场景 12—14、17、19、31", result: "形成符合目标市场规范且全程可追溯的图片候选与冻结资产。" },
  { id: "pricing-profit-059", page: "利润模拟", route: "/pricing/simulator", capability: "按真实重量、采购、汇率、仓配、平台费、广告、税费和退货准备比较乐观/基准/悲观情景。", object: "ProfitScenario", api: "/profit-scenarios · /cost-components · /exchange-rates · /quotes", states: "未测算、草稿、有效、过期、不可用于生产", permissions: "定价/运营；保存报价受控", recovery: "缺成本或汇率过期时标为不可用于生产，允许补值重算，不以 0 代替。", acceptance: "场景 12—14、16、19、31", result: "形成可编辑、可版本化、可解释的利润情景与报价输入。" },
  { id: "pricing-profit-060", page: "价格与利润门禁", route: "/pricing/gates", capability: "按组织、店铺、类目和履约配置最低利润/售价边界，评估报价、审批限时例外并追踪规则影响。", object: "PriceGuard / Approval", api: "/price-guards · /evaluations · /exceptions · /approvals", states: "通过、阻断、待审批、例外有效、例外过期", permissions: "定价负责人；审批职责分离", recovery: "规则变化使旧报价/刊登包过期；例外限定范围与有效期，不能永久绕过。", acceptance: "场景 12、14、16、18、19", result: "用户选择运行时获得真实门禁结果；进入刊登准备后门禁在后端生效。" },
  { id: "content-ai-048", page: "内容版本与审核", route: "/content/review", capability: "对目标市场文案和图片进行版本对照、字段级审核、退回修订、冻结和回退，保留人工修改与人工智能产物血缘。", object: "ContentReview / ContentVersion", api: "/content-reviews · /content-versions · /review-decisions", states: "待审核、审核中、已通过、已退回、已冻结、已过期", permissions: "content.review、content.freeze，审核与生成能力可分离配置", recovery: "撤权、并发修订或上游事实变化时拒绝旧版本冻结并返回差异；历史审核不可改写。", acceptance: "场景 12—14、16、17、19、31", result: "形成可审计、可回退且可被刊登准备引用的冻结内容版本。" },
  { id: "listing-online-products-061", page: "刊登准备池", route: "/publication/readiness", capability: "汇总类目属性、内容图片、价格利润、平台店铺和合规检查；按平台与店铺冻结待刊登商品包。", object: "ListingReadiness / ListingPackage", api: "/listing-readiness · /listing-packages · /freeze", states: "未准备、被阻断、待审核、可冻结、已冻结、已过期", permissions: "listing.prepare、listing.freeze，并受平台与店铺数据范围约束", recovery: "缺必填或低利润时字段级阻断；上游成本、属性或内容变化使旧包过期，不静默重写。", acceptance: "场景 12—19、24、31", result: "每个平台与店铺得到可追溯的冻结待刊登商品包。" },
  { id: "listing-online-products-063", page: "刊登校验与 Dry-run", route: "/publication/dry-run", capability: "以冻结商品包运行目标平台字段级预检，返回通过、警告、阻断和修复入口；当前严格零真实写入。", object: "PublicationDryRun / FieldValidation", api: "/publication-dry-runs · /field-validations", states: "待运行、运行中、通过、被阻断、可重试失败、结果过期", permissions: "listing.dry_run，并受平台、店铺和商品范围约束", recovery: "平台限流或字段变化时保留已完成结果，只重试失败步骤；真实写入能力与预检能力分离。", acceptance: "场景 14、16—19、24、31、34", result: "得到字段级、可修复、可审计且不会产生真实 Ozon 写入的预检结果。" },
];

const acceptance = [
  "结果推送候选时，身份、来源、商品规格、素材、市场、评分、版本和审计字段按转换契约无损保留；缺失值保留原因。",
  "同一强身份商品从不同运行再次推送时关联既有候选并追加入选来源，重复点击不会重复建档。",
  "只有图片或标题相似的对象只建立疑似关系，未经人工确认不得跨平台、供应商或站点自动合并。",
  "候选列表以真实缩略图为第一识别信息，桌面和窄屏均不出现表格与详情挤压。",
  "用户可编辑商品、商品规格、属性、图片、包装、价格和市场意向，并查看字段来源、版本差异和审计。",
  "并发编辑返回明确冲突和字段差异，允许刷新、另存或人工合并，不执行最后写入者静默覆盖。",
  "用户可以只运行任意一项工具；其他工具保持未执行，不阻止生成标准商品草稿。",
  "候选只要满足商品身份、内部名称、一个商品规格或默认商品规格、来源记录、租户归属和市场意向/暂未指定，即可直接生成标准商品草稿。",
  "用户可选择新建标准商品、关联已有标准商品、拆成多个标准商品或暂不处理；重复提交保持幂等，改绑和拆分保留关系历史。",
  "候选字段转换到标准商品单元与商品规格时保留原值、规范值、字典/公式版本、置信度和采用主体；无法安全转换的字段转人工而非猜测。",
  "人工智能服务超时、余额不足、素材失败或第三方限流时保留已完成产物，允许只重试失败步骤或人工接管。",
  "合并重复候选时可以选择主记录和逐字段裁决，全部来源、任务和下游引用被迁移并可追溯。",
  "一个候选商品可同时维护俄罗斯/Ozon 与其他国家/平台意向，各市场类目、内容、图片、价格和状态互不覆盖。",
  "标准商品编辑器完成标准商品单元、商品规格、属性、媒体、包装、货源和市场意向真实持久化，刷新后状态一致。",
  "来源价格、规格或图片变化只生成差异和影响提示，不静默覆盖候选人工值或已冻结标准/市场版本。",
  "跨组织、越权字段、撤权后的异步任务和下载地址均被后端拒绝并留下审计。",
  "标准商品草稿交接到下游时冻结确切输入版本；后续上游变化把旧产物标记过期而非暗中重算。",
  "候选生命周期、业务处置、标准商品关系和可选任务使用独立状态字段，允许“有效 + 观察 + 已创建标准商品草稿”同时成立。",
];

export function OpsCandidateProductRequirementsPage() {
  return (
    <section className="gx-ops-requirements" aria-labelledby="ops-candidate-title">
      <header className="gx-ops-requirements__hero" id="candidate-overview">
        <div>
          <div className="gx-ops-requirements__meta">
            <span>PRD-SELECTION-SOURCING-002 · 第 14—18 章</span><span>产品真源投影</span><span>开发契约</span><span>非功能实现证明</span>
          </div>
          <p className="gx-ops-eyebrow"><Boxes size={15} /> 产品 · 主入口 · 商品生产</p>
          <h1 id="ops-candidate-title">候选商品与标准商品：完整产品与开发需求</h1>
          <p className="gx-ops-requirements__lead">
            本页定义“值得继续开发的商品”如何变成长期可维护的候选资产，再成为平台无关的标准商品单元与商品规格（SPU/SKU）。
            用户可以自由选择竞品、货源、利润、合规和人工智能工具；系统负责保留来源、版本、权限和下游影响。
          </p>
        </div>
        <div className="gx-ops-requirements__summary" aria-label="候选与标准商品需求摘要">
          <span><strong>4</strong> 组页面功能区</span><span><strong>6</strong> 类独立工具</span>
          <span><strong>8</strong> 组主数据编辑区</span><span><strong>0</strong> 条强制加工流水线</span>
        </div>
      </header>

      <div className="gx-ops-requirements__scope-note">
        <AlertTriangle aria-hidden="true" />
        <div><strong>需求中心，不是虚假可用入口</strong><p>本页说明完整开发结果；是否已实现仍以正式业务路由、服务接口、数据库、权限和端到端测试为准。</p></div>
      </div>

      <OpsUnifiedProductFlowChange focus="production" />

      <StickyAnchorNavigation ariaLabel="候选与标准商品页面目录" items={candidateRequirementSections} />

      <main className="gx-ops-requirements__content">
        <OpsNavigationArchitectureRequirements />
        <section className="gx-ops-requirements__section" id="candidate-flow">
          <div className="gx-ops-requirements__section-heading"><Workflow /><div><span>01 · 主链路</span><h2>从选品结果到多市场商品生产</h2></div></div>
          <div className="gx-ops-requirements__workflow gx-ops-requirements__workflow--five" data-testid="candidate-master-flow">
            {flowSteps.map(([number, title, body], index) => <article key={number}><b>{number}</b><h3>{title}</h3><p>{body}</p>{index < flowSteps.length - 1 && <ArrowRight aria-hidden="true" />}</article>)}
          </div>
          <div className="gx-ops-requirements__rule"><CircleDot /><div><strong>未执行不等于不合格</strong><p>竞品、货源、利润、合规、人工智能内容和人工智能图片是独立工具。用户可跳过任何工具直接生成标准商品草稿；真正进入平台刊登预检或正式刊登时，平台强制字段和禁限售规则仍不可绕过。</p></div></div>
        </section>

        <section className="gx-ops-requirements__section" id="candidate-tree">
          <div className="gx-ops-requirements__section-heading"><Route /><div><span>02 · 信息架构</span><h2>一级与二级功能入口</h2></div></div>
          <p className="gx-ops-requirements__section-intro">四组页面功能区共享同一候选商品上下文，但每项能力操作独立对象和状态，不能用同一张页面换标题。</p>
          <div className="gx-ops-requirements__feature-tree" data-testid="candidate-master-feature-tree">
            {featureTree.map((branch, index) => <article key={branch.title}><div className="gx-ops-requirements__tree-index">0{index + 1}</div><div><span>{branch.object}</span><h3>{branch.title}</h3><ul>{branch.children.map((child) => <li key={child}><CheckCircle2 />{child}</li>)}</ul><footer><strong>最终交付结果</strong><p>{branch.result}</p></footer></div></article>)}
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="candidate-page">
          <div className="gx-ops-requirements__section-heading"><ListChecks /><div><span>03 · 页面</span><h2>候选商品页面结构与完整能力</h2></div></div>
          <div className="gx-ops-requirements__architecture-map">
            {candidatePageAreas.map(([title, body], index) => <article key={title}><span>{String(index + 1).padStart(2, "0")}</span><div><h3>{title}</h3><p>{body}</p></div></article>)}
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="candidate-data">
          <div className="gx-ops-requirements__section-heading"><Database /><div><span>04 · 数据</span><h2>候选商品必须保留的规范信息</h2></div></div>
          <div className="gx-ops-requirements__matrix-wrap">
            <table className="gx-ops-requirements__matrix gx-ops-requirements__matrix--wide"><thead><tr><th>字段域</th><th>必须保存的字段与语义</th><th>必填与默认</th><th>来源与更新规则</th></tr></thead><tbody>
              {candidateFields.map(([group, fields, required, update]) => <tr key={group}><th scope="row">{group}</th><td>{fields}</td><td>{required}</td><td>{update}</td></tr>)}
            </tbody></table>
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="candidate-tools">
          <div className="gx-ops-requirements__section-heading"><Sparkles /><div><span>05 · 工具</span><h2>六类可选加工能力及边界</h2></div></div>
          <div className="gx-ops-requirements__matrix-wrap">
            <table className="gx-ops-requirements__matrix gx-ops-requirements__matrix--wide"><thead><tr><th>工具</th><th>输入</th><th>必须产出</th><th>不可妥协边界</th></tr></thead><tbody>
              {optionalTools.map(([tool, input, output, boundary]) => <tr key={tool}><th scope="row">{tool}</th><td>{input}</td><td>{output}</td><td>{boundary}</td></tr>)}
            </tbody></table>
          </div>
        </section>

        <section className="gx-ops-requirements__section" id="master-editor">
          <div className="gx-ops-requirements__section-heading"><FilePenLine /><div><span>06 · 主数据</span><h2>标准商品编辑器与主数据契约</h2></div></div>
          <div className="gx-ops-requirements__field-grid gx-ops-requirements__field-grid--two">
            {masterEditorAreas.map(([title, body]) => <article key={title}><h3>{title}</h3><p>{body}</p></article>)}
          </div>
          <div className="gx-ops-requirements__rule"><GitCompareArrows /><div><strong>来源变化只生成差异</strong><p>来源价格、商品规格、属性或图片变化后，系统生成字段级差异、受影响候选/标准/市场版本和建议动作；任何自动同步都必须经过规则和权限，不得覆盖人工值或冻结版本。</p></div></div>
        </section>

        <section className="gx-ops-requirements__section" id="candidate-to-master">
          <div className="gx-ops-requirements__section-heading"><PackageCheck /><div><span>07 · 转换契约</span><h2>候选商品如何安全生成或关联标准商品主数据</h2></div></div>
          <p className="gx-ops-requirements__section-intro">这不是一个“生成”按钮。开发者必须同时实现最低输入、字段转换、商品规格生成、去重关联、幂等、冲突裁决、关系历史和下游影响。</p>
          <div className="gx-ops-requirements__architecture-map">
            {candidateToMasterRules.map(([title, body], index) => <article key={title}><span>{String(index + 1).padStart(2, "0")}</span><div><h3>{title}</h3><p>{body}</p></div></article>)}
          </div>
          <h3 className="gx-ops-requirements__subheading">写入动作、事务与幂等返回</h3>
          <div className="gx-ops-requirements__matrix-wrap"><table className="gx-ops-requirements__matrix gx-ops-requirements__matrix--wide"><thead><tr><th>用户动作</th><th>负责写操作</th><th>事务语义</th><th>幂等、冲突与返回结果</th></tr></thead><tbody>{candidateToMasterActions.map(([action, endpoint, semantics, result]) => <tr key={action}><th scope="row">{action}</th><td><code>{endpoint}</code></td><td>{semantics}</td><td>{result}</td></tr>)}</tbody></table></div>
          <h3 className="gx-ops-requirements__subheading">候选字段到标准商品的数据转换</h3>
          <div className="gx-ops-requirements__matrix-wrap"><table className="gx-ops-requirements__matrix gx-ops-requirements__matrix--wide"><thead><tr><th>数据域</th><th>转换行为</th><th>最低要求</th><th>后续更新规则</th></tr></thead><tbody>{candidateToMasterFields.map(([group, behavior, required, update]) => <tr key={group}><th scope="row">{group}</th><td>{behavior}</td><td>{required}</td><td>{update}</td></tr>)}</tbody></table></div>
          <div className="gx-ops-requirements__rule"><CircleDot /><div><strong>可跳过工具，不可跳过数据身份</strong><p>竞品、货源匹配、利润、合规、人工智能文案和人工智能图片均可不执行；但商品身份、内部名称、商品规格或默认规格、来源记录、租户归属和市场意向/暂未指定必须满足最低生成条件。</p></div></div>
        </section>

        <section className="gx-ops-requirements__section" id="candidate-state">
          <div className="gx-ops-requirements__section-heading"><ShieldCheck /><div><span>08 · 状态与权限</span><h2>正交状态机与后端权限校验</h2></div></div>
          <div className="gx-ops-requirements__state-lanes">
            {stateLanes.map(([lane, states]) => <article key={lane}><h3>{lane}</h3><p>{states}</p></article>)}
          </div>
          <div className="gx-ops-requirements__matrix-wrap">
            <table className="gx-ops-requirements__matrix"><thead><tr><th>动作</th><th>所需能力与数据范围</th><th>强制控制</th></tr></thead><tbody>
              {permissionRows.map(([action, abilities, control]) => <tr key={action}><th scope="row">{action}</th><td>{abilities}</td><td>{control}</td></tr>)}
            </tbody></table>
          </div>
          <p className="gx-ops-requirements__section-intro">岗位名称只作为可编辑权限预设示例；正式授权由自定义角色包含的能力项与组织、业务空间、国家、平台、店铺、项目和商品数据范围共同决定。</p>
        </section>

        <section className="gx-ops-requirements__section" id="candidate-contract">
          <div className="gx-ops-requirements__section-heading"><Layers3 /><div><span>09 · 工程契约</span><h2>入口、接口、状态、权限与交付矩阵</h2></div></div>
          <p className="gx-ops-requirements__section-intro">一个入口只有页面、服务接口、持久化、状态、权限和验收全部成立，才允许从“部分实现”升级为“已实现”。</p>
          <OpsDeliveryContractCards rows={contractRows} />
        </section>

        <section className="gx-ops-requirements__section" id="candidate-acceptance">
          <div className="gx-ops-requirements__section-heading"><ClipboardCheck /><div><span>10 · 完成定义</span><h2>最终必须通过的交付结果</h2></div></div>
          <ol className="gx-ops-requirements__acceptance">{acceptance.map((item, index) => <li key={item}><span>{String(index + 1).padStart(2, "0")}</span><p>{item}</p></li>)}</ol>
          <OpsRequirementScenarioCatalog />
          <footer className="gx-ops-requirements__footer-note">
            <strong>上下游交接</strong><p>上游“选品与采集”负责形成可信、可解释的具体商品和来源事实；本页从用户确认长期保留开始，形成候选资产与标准主数据。</p>
            <a className="gx-ops-requirements__page-link" href="/ops/product-requirements/sourcing"><ArrowLeft size={16} />返回选品与采集需求</a>
          </footer>
        </section>
      </main>
    </section>
  );
}
