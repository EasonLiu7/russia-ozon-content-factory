const SCENARIOS = [
  "创建选品项目，选择三种预设，修改条件和权重，启用两个用户硬门禁并保存。",
  "复制项目、另存为团队模板，原项目及历史版本不受影响。",
  "使用项目版本 V1 运行选品，页面展示真实覆盖范围、缺失率和逐分片状态。",
  "运行部分失败时仍可查看成功结果，并可只重试失败分片。",
  "结果池以真实缩略图和完整商品信息展示推荐、观察和淘汰及原因。",
  "人工把一个淘汰商品改为观察，系统保留自动结论、改判原因和审计。",
  "修改项目条件形成 V2，再运行后能与 V1 比较新增、消失、分级和证据变化。",
  "未保存结果七天后进入回收站，可在保留期内恢复；已保存结果不受影响。",
  "批量推送候选商品时重复点击不会重复创建；部分失败可逐项恢复。",
  "同一来源商品从另一次运行再次入选，默认关联既有候选并增加入选来源。",
  "候选商品可以不执行竞品、货源、利润和合规，直接生成标准商品草稿。",
  "用户可以只运行任意一个可选能力，其他能力保持“未执行”而非“不合格”。",
  "候选商品页面可以编辑标题、类目、属性、SKU、图片、包装和价格，并查看原始来源对照。",
  "来源价格、SKU 或图片变化产生差异版本，不静默覆盖人工修订或标准商品。",
  "无权限用户不能查看、运行、保存、推送、导出或修改其他组织和业务空间数据。",
  "并发编辑产生清晰冲突，不出现静默覆盖。",
  "验证码、限流、授权失效、字段缺失、素材失效和第三方超时均有可操作恢复路径。",
  "页面从正式官网导航可达，加载、空、错误、部分成功、冲突和无权限状态完整。",
  "刷新页面后项目、运行、结果、候选和任务状态仍与后端持久化一致。",
  "自动化测试覆盖权限、幂等、版本、清理、去重、状态机、批量部分失败和核心端到端流程。",
  "十二种系统预设分别能用自带默认范围、条件、权重和缺失策略完成试算；不存在只有名称的空模板。",
  "固定门禁样本在 AND、OR、五种缺失策略和高低分冲突下得到确定且可重复的推荐、观察或淘汰结论。",
  "结果推送候选后，身份、来源、SKU、素材、市场、评分、版本和审计字段按转换契约无损保留；缺失值保留原因。",
  "一个候选商品可以同时拥有俄罗斯/Ozon 与其他国家/平台市场意向，市场内容和状态互不覆盖。",
  "定时项目在业务空间时区触发，达到数量、时间、费用、限流或异常比例阈值后准确熔断并通知。",
  "单链接、批量链接、关键词/类目/整店发现、自动采集和自有供应链导入分别按唯一去向生成正确对象，不出现含义模糊的候选池。",
  "自动采集遇到验证码、授权过期或执行终端掉线时暂停并转人工；恢复后只续跑未完成分片。",
  "导出只包含用户当前有权查看且按规则脱敏的字段；撤权后历史下载地址失效并记录审计。",
  "项目、模板和采集策略的归档、恢复、克隆和旧版本恢复均创建正确版本，不改写历史运行。",
  "合并重复候选时可选择主记录、解决字段冲突并保留全部引用；满足安全条件时可撤销，存在下游引用时进入受控拆分。",
  "结果池已有轻量竞品或供应商信号时，候选深度竞品、货源和风险任务仍准确显示“未执行”；运行后才进入自己的完成状态。",
  "运行完成第 7 天临时结果移出正常结果池，第 14 天只清理允许清理的重载荷；身份、评分摘要、证据摘要和清理墓碑仍可比较和审计。",
  "强身份键相同的对象正确去重；只有图片或标题相似时只建立疑似关系，绝不跨平台或供应商自动合并。",
  "用户不运行 market-selection-015 风险初筛时仍可推送候选和生成标准商品草稿；真正 Dry-run/刊登仍执行平台不可绕过要求。",
  "类目或关键词机会先形成字段完整的 OpportunitySignal，保存和展开状态可追溯；展开后生成具体商品结果，信号本身没有推送候选或生成标准商品动作。",
  "归档选品项目恢复后统一为“已暂停”，定时计划保持禁用；只有用户重新确认授权、配额和执行预览后才能启用。",
  "source-hub-018 用同一张图片召回多个来源商品，展示图片、标题、属性、规格和 SKU 分项相似度及冲突；未经人工确认不自动合并或认定同款。",
  "market-selection-011/012/013 分别把市场范围、机会条件或具体竞品交接到选品项目，交接后保留来源入口、对象版本和审计，且三个专业入口仍保有各自独立页面和状态。",
] as const;

export const OPS_REQUIREMENT_SCENARIOS = SCENARIOS.map((text, index) => ({
  id: `E2E-${String(index + 1).padStart(2, "0")}`,
  text,
}));

const parseScenarioSpec = (spec: string) => {
  const body = spec.replace(/^场景\s*/, "");
  const numbers: number[] = [];
  for (const token of body.split("、")) {
    const range = token.match(/^(\d+)[—-](\d+)$/);
    if (range) {
      for (let value = Number(range[1]); value <= Number(range[2]); value += 1) numbers.push(value);
      continue;
    }
    const value = Number(token);
    if (Number.isInteger(value)) numbers.push(value);
  }
  return [...new Set(numbers)].filter((value) => value >= 1 && value <= OPS_REQUIREMENT_SCENARIOS.length);
};

export function OpsScenarioReferences({ spec }: { spec: string }) {
  const references = parseScenarioSpec(spec);
  return (
    <span className="gx-ops-requirements__scenario-links">
      {references.map((number) => {
        const id = `E2E-${String(number).padStart(2, "0")}`;
        return <a key={id} href={`#scenario-${id}`} data-scenario-reference={id}>{id}</a>;
      })}
    </span>
  );
}

export function OpsRequirementScenarioCatalog() {
  return (
    <details className="gx-ops-requirements__scenario-catalog">
      <summary>展开统一端到端验收场景（E2E-01—E2E-38）</summary>
      <ol>
        {OPS_REQUIREMENT_SCENARIOS.map((scenario) => (
          <li id={`scenario-${scenario.id}`} key={scenario.id} data-scenario-id={scenario.id}>
            <code>{scenario.id}</code><p>{scenario.text}</p>
          </li>
        ))}
      </ol>
    </details>
  );
}
