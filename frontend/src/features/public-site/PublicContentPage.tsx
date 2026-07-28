import { ArrowLeft } from "lucide-react";
import { Link } from "react-router-dom";

import { PUBLIC_CAPABILITIES } from "./content";

type PublicPage = "features" | "privacy" | "roadmap" | "terms";

const PAGE_CONTENT: Record<
  Exclude<PublicPage, "features">,
  { body: readonly string[]; eyebrow: string; title: string }
> = {
  roadmap: {
    body: [
      "当前阶段优先交付可公开观察的产品入口、最终 ERP 工作台外壳和商业化租户底座。",
      "后续将依次推进 AI 内容生产、受控平台写入、多店铺运营与更完整的经营分析能力。每一次生产写入都会先经过 dry-run、审计和可恢复验证。",
    ],
    eyebrow: "PRODUCT ROADMAP",
    title: "公开路线图",
  },
  privacy: {
    body: [
      "光序 ERP 仅为提供受邀测试、账户安全和产品改进而处理必要信息。公开官网不会请求业务接口，也不会采集店铺凭据。",
      "平台授权、客户数据与素材资产按租户隔离；正式商业测试前将补充完整的数据保留、导出和删除机制。",
    ],
    eyebrow: "PRIVACY",
    title: "隐私政策",
  },
  terms: {
    body: [
      "光序 ERP 当前处于邀请制测试阶段。未经明确授权，系统不会向第三方电商平台执行生产写入。",
      "会员费用不包含第三方模型 Token、图片存储及外部平台产生的费用；正式付费服务启用前会展示清晰的套餐、用量和账单规则。",
    ],
    eyebrow: "TERMS",
    title: "服务条款",
  },
};

export function PublicContentPage({ page }: { page: PublicPage }) {
  const content =
    page === "features"
      ? {
          body: [
            "光序 ERP 以商品事实为核心，把货源、内容、渠道、店铺、自动化任务和经营结果连接在同一个可审计工作空间中。",
          ],
          eyebrow: "PRODUCT CAPABILITIES",
          title: "覆盖跨境商品运营的关键链路",
        }
      : PAGE_CONTENT[page];

  return (
    <div className="gx-public gx-public-document">
      <header className="gx-public-document__header">
        <Link to="/">
          <ArrowLeft aria-hidden="true" size={17} />
          返回首页
        </Link>
        <span>光序 ERP · 邀请制测试</span>
      </header>
      <main>
        <p className="gx-public-eyebrow">{content.eyebrow}</p>
        <h1>{content.title}</h1>
        {content.body.map((paragraph) => (
          <p key={paragraph}>{paragraph}</p>
        ))}
        {page === "features" ? (
          <div className="gx-public-document__grid">
            {PUBLIC_CAPABILITIES.map(({ description, title }) => (
              <article key={title}>
                <h2>{title}</h2>
                <p>{description}</p>
              </article>
            ))}
          </div>
        ) : null}
      </main>
    </div>
  );
}
