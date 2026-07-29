import { ArrowRight, CheckCircle2 } from "lucide-react";
import { Link } from "react-router-dom";

import { tryReadBuildInfo, type BuildInfo } from "@/shared/buildInfo";

import { PUBLIC_CAPABILITIES, PUBLIC_NAVIGATION } from "./content";

export function PublicHomePage({
  buildInfo = tryReadBuildInfo(),
  workspaceOrigin = import.meta.env.VITE_WORKSPACE_ORIGIN ?? window.location.origin,
}: {
  buildInfo?: BuildInfo | null;
  workspaceOrigin?: string;
}) {
  const workspaceLoginUrl = new URL("/login", workspaceOrigin);
  workspaceLoginUrl.searchParams.set("returnTo", "/workspace/imports");

  return (
    <div className="gx-public">
      <header className="gx-public-header">
        <Link className="gx-public-brand" to="/" aria-label="光序 ERP 首页">
          <span className="gx-public-brand__mark" aria-hidden="true">
            光
          </span>
          <span>
            <strong>光序 ERP</strong>
            <small>跨境电商自动化运营系统</small>
          </span>
        </Link>
        <nav className="gx-public-nav" aria-label="官网导航">
          {PUBLIC_NAVIGATION.slice(0, 2).map((item) => (
            <Link key={item.to} to={item.to}>
              {item.label}
            </Link>
          ))}
        </nav>
        <a className="gx-public-login" href={workspaceLoginUrl.toString()}>
          进入受邀工作台
          <ArrowRight aria-hidden="true" size={17} />
        </a>
      </header>

      <main>
        <section className="gx-public-hero">
          <div className="gx-public-hero__copy">
            <p className="gx-public-eyebrow">GUANGXU COMMERCE OS · EARLY ACCESS</p>
            <h1>把跨境商品运营，从重复劳动变成可控流水线</h1>
            <p className="gx-public-hero__lead">
              从货源采集、商品治理和智能内容，到多平台刊登、店铺运营与经营分析。
              光序 ERP 正在构建一套可追溯、可协同、可持续扩展的自动化工作系统。
            </p>
            <div className="gx-public-actions">
              <Link className="gx-public-button gx-public-button--primary" to="/features">
                查看产品能力
                <ArrowRight aria-hidden="true" size={18} />
              </Link>
              <Link className="gx-public-button" to="/roadmap">
                了解建设路线
              </Link>
            </div>
            <ul className="gx-public-proof" aria-label="产品原则">
              {["事实可追溯", "人工可接管", "生产写入有门禁"].map((item) => (
                <li key={item}>
                  <CheckCircle2 aria-hidden="true" size={17} />
                  {item}
                </li>
              ))}
            </ul>
          </div>
          <div className="gx-public-hero__visual" aria-label="自动化运营流程示意">
            <div className="gx-public-orbit gx-public-orbit--one" />
            <div className="gx-public-orbit gx-public-orbit--two" />
            <div className="gx-public-flow-card gx-public-flow-card--source">
              <span>01 · 货源</span>
              <strong>采集与清洗</strong>
              <small>1688 · 供应商 · 素材</small>
            </div>
            <div className="gx-public-flow-card gx-public-flow-card--core">
              <span>02 · 商品中台</span>
              <strong>事实驱动内容</strong>
              <small>属性 · AI 图片 · 多语文案</small>
            </div>
            <div className="gx-public-flow-card gx-public-flow-card--channel">
              <span>03 · 渠道</span>
              <strong>多店铺协同</strong>
              <small>Ozon · 更多跨境平台</small>
            </div>
          </div>
        </section>

        <section className="gx-public-capabilities" aria-labelledby="capabilities-title">
          <div className="gx-public-section-heading">
            <p>ONE CONTROL PLANE</p>
            <h2 id="capabilities-title">一套资料底座，贯穿商品运营全链路</h2>
          </div>
          <div className="gx-public-capability-grid">
            {PUBLIC_CAPABILITIES.map(({ description, icon: Icon, title }) => (
              <article className="gx-public-capability" key={title}>
                <span className="gx-public-capability__icon">
                  <Icon aria-hidden="true" size={21} />
                </span>
                <h3>{title}</h3>
                <p>{description}</p>
              </article>
            ))}
          </div>
        </section>
      </main>

      <footer className="gx-public-footer">
        <span>
          © 2026 光序 ERP · 当前为邀请制测试阶段
          {buildInfo ? (
            <small className="gx-public-build">
              {buildInfo.channel} · v{buildInfo.version} ·{" "}
              {buildInfo.gitSha.slice(0, 12)}
            </small>
          ) : null}
        </span>
        <nav aria-label="法律信息">
          {PUBLIC_NAVIGATION.slice(2).map((item) => (
            <Link key={item.to} to={item.to}>
              {item.label}
            </Link>
          ))}
        </nav>
      </footer>
    </div>
  );
}
