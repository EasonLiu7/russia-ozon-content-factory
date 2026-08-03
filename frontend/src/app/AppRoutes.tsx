import { Alert } from "antd";
import { useQueryClient } from "@tanstack/react-query";
import { lazy, Suspense, type ReactNode } from "react";
import {
  Navigate,
  Outlet,
  Route,
  Routes,
  useLocation,
  useNavigate,
  useParams,
  useSearchParams,
} from "react-router";

import { logout } from "@/features/auth/api";
import type { AuthenticatedUser } from "@/features/auth/types";
import { PublicContentPage } from "@/features/public-site/PublicContentPage";
import { PublicHomePage } from "@/features/public-site/PublicHomePage";
import { RequireOpsAccess } from "@/features/ops/RequireOpsAccess";
import { NotFoundPage } from "@/pages/NotFoundPage";
import { readAppChannel } from "@/shared/buildInfo";
import {
  OrganizationProvider,
  useOrganization,
} from "@/features/organization/OrganizationProvider";

import { AppShell } from "./AppShell";
import { IMPORTS_ROUTE } from "./navigation";
import { sessionQueryKey } from "./queryClient";
import { RequireCapability } from "./RequireCapability";
import { RequireSession } from "./RequireSession";
import {
  sharedRouteViewId,
  type SharedRouteKey,
} from "./sharedRouteFocus";

function RequireSharedRouteCapability({ route }: { route: SharedRouteKey }) {
  const [searchParams] = useSearchParams();
  return (
    <RequireCapability
      navigationItemId={sharedRouteViewId(route, searchParams)}
    />
  );
}

const LoginPage = lazy(async () => {
  const module = await import("@/features/auth/LoginPage");
  return { default: module.LoginPage };
});

const ImportListPage = lazy(async () => {
  const module = await import("@/features/imports/ImportListPage");
  return { default: module.ImportListPage };
});

const ProductSkusPage = lazy(async () => {
  const module = await import("@/features/production/ProductSkusPage");
  return { default: module.ProductSkusPage };
});

const ProductWorkbenchPage = lazy(async () => {
  const module = await import("@/features/merchandising/ProductWorkbenchPage");
  return { default: module.ProductWorkbenchPage };
});

const SourcePairingPage = lazy(async () => {
  const module = await import("@/features/merchandising/MerchandisingEntryPages");
  return { default: module.SourcePairingPage };
});
const CategoryAttributePage = lazy(async () => {
  const module = await import("@/features/merchandising/MerchandisingEntryPages");
  return { default: module.CategoryAttributePage };
});
const ProductQualityPage = lazy(async () => {
  const module = await import("@/features/merchandising/MerchandisingEntryPages");
  return { default: module.ProductQualityPage };
});
const ProfitSimulatorPage = lazy(async () => {
  const module = await import("@/features/merchandising/MerchandisingEntryPages");
  return { default: module.ProfitSimulatorPage };
});
const ProfitGatePage = lazy(async () => {
  const module = await import("@/features/merchandising/MerchandisingEntryPages");
  return { default: module.ProfitGatePage };
});
const ListingReadinessPage = lazy(async () => {
  const module = await import("@/features/merchandising/MerchandisingEntryPages");
  return { default: module.ListingReadinessPage };
});
const ListingDryRunPage = lazy(async () => {
  const module = await import("@/features/merchandising/MerchandisingEntryPages");
  return { default: module.ListingDryRunPage };
});

const FactWorkbenchPage = lazy(async () => {
  const module = await import("@/features/evidence/FactWorkbenchPage");
  return { default: module.FactWorkbenchPage };
});

const SourceIntakePage = lazy(async () => {
  const module = await import("@/features/sourcing/SourceIntakePage");
  return { default: module.SourceIntakePage };
});

const SelectionWorkbenchPage = lazy(async () => {
  const module = await import("@/features/selection/SelectionWorkbenchPage");
  return { default: module.SelectionWorkbenchPage };
});

const CapabilityStatusPage = lazy(async () => {
  const module = await import("@/app-shell/CapabilityStatusPage");
  return { default: module.CapabilityStatusPage };
});

const SourceTaskPage = lazy(async () => {
  const module = await import("@/features/sourcing/SourceIntakePage");
  return { default: module.SourceTaskPage };
});

const SourceAdapterPage = lazy(async () => {
  const module = await import("@/features/sourcing/SourceIntakePage");
  return { default: module.SourceAdapterPage };
});

const SourceLibraryPage = lazy(async () => {
  const module = await import("@/features/sourcing/SourceLibraryPage");
  return { default: module.SourceLibraryPage };
});

const SourceRulesPage = lazy(async () => {
  const module = await import("@/features/sourcing/SourceRulesPage");
  return { default: module.SourceRulesPage };
});

const ContentStudioPage = lazy(async () => {
  const module = await import("@/features/content/ContentStudioPage");
  return { default: module.ContentStudioPage };
});

const ContentReviewPage = lazy(async () => {
  const module = await import("@/features/content/ContentReviewPage");
  return { default: module.ContentReviewPage };
});

const ImageStudioPage = lazy(async () => {
  const module = await import("@/features/images/ImageStudioPage");
  return { default: module.ImageStudioPage };
});

const PlatformProductsPage = lazy(async () => {
  const module = await import("@/features/operations/PlatformProductsPage");
  return { default: module.PlatformProductsPage };
});

const CommerceObservationPage = lazy(async () => {
  const module = await import("@/features/operations/CommerceObservationPage");
  return { default: module.CommerceObservationPage };
});

const FulfillmentPage = lazy(async () => {
  const module = await import("@/features/operations/FulfillmentPage");
  return { default: module.FulfillmentPage };
});

const FinanceObservationPage = lazy(async () => {
  const module = await import("@/features/operations/FinanceObservationPage");
  return { default: module.FinanceObservationPage };
});

const InsightObservationPage = lazy(async () => {
  const module = await import("@/features/operations/InsightObservationPage");
  return { default: module.InsightObservationPage };
});

const OperationsDashboardPage = lazy(async () => {
  const module = await import("@/features/operations/OperationsDashboardPage");
  return { default: module.OperationsDashboardPage };
});

const AutomationSuggestionsPage = lazy(async () => {
  const module = await import("@/features/operations/AutomationSuggestionsPage");
  return { default: module.AutomationSuggestionsPage };
});

const OrganizationSettingsPage = lazy(async () => {
  const module = await import(
    "@/features/organization/OrganizationSettingsPage"
  );
  return { default: module.OrganizationSettingsPage };
});

const BillingOverviewPage = lazy(async () => {
  const module = await import("@/features/billing-ui/BillingOverviewPage");
  return { default: module.BillingOverviewPage };
});

const OpsShell = lazy(async () => {
  const module = await import("@/features/ops/OpsShell");
  return { default: module.OpsShell };
});

const OpsDashboardPage = lazy(async () => {
  const module = await import("@/features/ops/OpsDashboardPage");
  return { default: module.OpsDashboardPage };
});

const OpsSecurityPage = lazy(async () => {
  const module = await import("@/features/ops/OpsSecurityPage");
  return { default: module.OpsSecurityPage };
});

const OpsSourcingRequirementsPage = lazy(async () => {
  const module = await import("@/features/ops/OpsSourcingRequirementsPage");
  return { default: module.OpsSourcingRequirementsPage };
});

const OpsCandidateProductRequirementsPage = lazy(async () => {
  const module = await import(
    "@/features/ops/OpsCandidateProductRequirementsPage"
  );
  return { default: module.OpsCandidateProductRequirementsPage };
});

function LazyRoute({
  children,
  label,
}: {
  children: ReactNode;
  label: string;
}) {
  return (
    <Suspense fallback={<p role="status">{label}</p>}>
      {children}
    </Suspense>
  );
}

function ProtectedAppShell() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const session = queryClient.getQueryData<AuthenticatedUser>(sessionQueryKey);
  const organization = useOrganization();

  async function handleLogout() {
    await logout(queryClient);
    navigate("/login", { replace: true });
  }

  return (
    <AppShell
      accountEmail={session?.email}
      capabilities={organization.capabilities}
      onLogout={handleLogout}
    >
      <Outlet />
    </AppShell>
  );
}

export function AppRoutes() {
  return readAppChannel() === "ops" ? <OpsRouteTree /> : <ErpRouteTree />;
}

function OpsRouteTree() {
  return (
    <Routes>
      <Route path="/" element={<Navigate to="/ops" replace />} />
      <Route
        path="/login"
        element={
          <LazyRoute label="正在加载 OPS 登录页面…">
            <LoginPage />
          </LazyRoute>
        }
      />
      <Route element={<RequireSession />}>
        <Route element={<RequireOpsAccess />}>
          <Route
            element={
              <LazyRoute label="正在加载 OPS 工作台……">
                <OpsShell />
              </LazyRoute>
            }
          >
            <Route
              path="/ops"
              element={
                <LazyRoute label="正在加载运行概览……">
                  <OpsDashboardPage />
                </LazyRoute>
              }
            />
            <Route
              path="/ops/product-requirements/sourcing"
              element={
                <LazyRoute label="正在加载采集产品需求…">
                  <OpsSourcingRequirementsPage />
                </LazyRoute>
              }
            />
            <Route
              path="/ops/product-requirements/candidate-products"
              element={
                <LazyRoute label="正在加载候选商品与标准商品需求…">
                  <OpsCandidateProductRequirementsPage />
                </LazyRoute>
              }
            />
            <Route
              path="/ops/account/security"
              element={
                <LazyRoute label="正在加载账号安全……">
                  <OpsSecurityPage />
                </LazyRoute>
              }
            />
          </Route>
        </Route>
      </Route>
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}

function ErpRouteTree() {
  return (
    <Routes>
      <Route path="/" element={<PublicHomePage />} />
      <Route
        path="/features"
        element={<PublicContentPage page="features" />}
      />
      <Route path="/roadmap" element={<PublicContentPage page="roadmap" />} />
      <Route path="/privacy" element={<PublicContentPage page="privacy" />} />
      <Route path="/terms" element={<PublicContentPage page="terms" />} />
      <Route path="/imports" element={<Navigate to={IMPORTS_ROUTE} replace />} />
      <Route
        path="/login"
        element={
          <LazyRoute label="正在加载登录页面…">
            <LoginPage />
          </LazyRoute>
        }
      />
      <Route element={<RequireSession />}>
        <Route path="/workspace/*" element={<LegacyWorkspaceRedirect />} />
        <Route
          path="/o/:organizationSlug/w/:workspaceSlug"
          element={
            <OrganizationProvider>
              <ProtectedAppShell />
            </OrganizationProvider>
          }
        >
          <Route
            element={<RequireSharedRouteCapability route="dashboard" />}
          >
            <Route
              path="dashboard"
              element={
                <LazyRoute label="正在加载经营总览…">
                  <OperationsDashboardPage />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            element={
              <RequireSharedRouteCapability route="automation" />
            }
          >
            <Route
              path="automation/suggestions"
              element={
                <LazyRoute label="正在加载自动化建议…">
                  <AutomationSuggestionsPage />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            element={
              <RequireCapability navigationItemId="owned-product-import" />
            }
          >
            <Route
              path="imports"
              element={
                <LazyRoute label="正在加载导入任务…">
                  <ImportListPage />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            element={
              <RequireCapability navigationItemId="product-hub-034" />
            }
          >
            <Route
              path="products/:productId/skus"
              element={
                <LazyRoute label="正在加载 SKU 制作配置…">
                  <ProductSkusPage />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            element={
              <RequireCapability navigationItemId="product-hub-032" />
            }
          >
            <Route
              path="products/master"
              element={
                <LazyRoute label="正在加载标准商品中台…">
                  <ProductWorkbenchPage />
                </LazyRoute>
              }
            />
          </Route>
          <Route element={<RequireCapability navigationItemId="product-hub-033" />}>
            <Route
              path="products/intake"
              element={<LazyRoute label="正在加载商品认领与标准化…"><ProductWorkbenchPage focus="intake" /></LazyRoute>}
            />
          </Route>
          <Route element={<RequireCapability navigationItemId="product-hub-035" />}>
            <Route
              path="products/sources"
              element={<LazyRoute label="正在加载货源配对…"><SourcePairingPage /></LazyRoute>}
            />
          </Route>
          <Route element={<RequireCapability navigationItemId="product-hub-036" />}>
            <Route
              path="products/mappings"
              element={<LazyRoute label="正在加载类目与属性…"><CategoryAttributePage /></LazyRoute>}
            />
          </Route>
          <Route element={<RequireCapability navigationItemId="product-hub-040" />}>
            <Route
              path="products/quality"
              element={<LazyRoute label="正在加载商品质检与生命周期…"><ProductQualityPage /></LazyRoute>}
            />
          </Route>
          <Route
            element={
              <RequireCapability navigationItemId="content-ai-041" />
            }
          >
            <Route
              path="products/:productId/facts"
              element={
                <LazyRoute label="正在加载商品事实证据…">
                  <FactWorkbenchPage />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            element={
              <RequireCapability navigationItemId="market-selection-014" />
            }
          >
            <Route
              path="selection/projects"
              element={
                <LazyRoute label="正在加载选品项目与结果池…">
                  <SelectionWorkbenchPage />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            element={
              <RequireCapability navigationItemId="source-hub-016" />
            }
          >
            <Route
              path="sourcing/intake"
              element={
                <LazyRoute label="正在加载货源采集…">
                  <SourceIntakePage />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            element={
              <RequireCapability navigationItemId="source-collection-tasks" />
            }
          >
            <Route
              path="sourcing/tasks"
              element={
                <LazyRoute label="正在加载采集任务…">
                  <SourceTaskPage />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            element={
              <RequireCapability navigationItemId="source-hub-020" />
            }
          >
            <Route
              path="sourcing/adapter"
              element={
                <LazyRoute label="正在加载采集器交接…">
                  <SourceAdapterPage />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            element={
              <RequireCapability navigationItemId="source-hub-021" />
            }
          >
            <Route
              path="sourcing/rules"
              element={
                <LazyRoute label="正在加载智能采集策略…">
                  <SourceRulesPage />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            element={
              <RequireCapability navigationItemId="content-ai-042" />
            }
          >
            <Route
              path="content/drafts"
              element={
                <LazyRoute label="正在加载俄语内容工作台…">
                  <ContentStudioPage />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            element={
              <RequireCapability navigationItemId="content-ai-048" />
            }
          >
            <Route
              path="content/review"
              element={
                <LazyRoute label="正在加载内容审核工作台…">
                  <ContentReviewPage />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            element={
              <RequireCapability navigationItemId="content-ai-044" />
            }
          >
            <Route
              path="content/images"
              element={
                <LazyRoute label="正在加载 AI 图片工坊…">
                  <ImageStudioPage />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            path="capabilities/:capabilityId"
            element={<CapabilityStatusRoute />}
          />
          <Route element={<RequireCapability navigationItemId="pricing-profit-059" />}>
            <Route
              path="pricing/simulator"
              element={<LazyRoute label="正在加载利润模拟…"><ProfitSimulatorPage /></LazyRoute>}
            />
          </Route>
          <Route
            element={
              <RequireCapability navigationItemId="source-hub-024" />
            }
          >
            <Route
              path="sourcing/library"
              element={
                <LazyRoute label="正在加载货源商品库…">
                  <SourceLibraryPage />
                </LazyRoute>
              }
            />
          </Route>
          <Route element={<RequireCapability navigationItemId="pricing-profit-060" />}>
            <Route
              path="pricing/gates"
              element={<LazyRoute label="正在加载价格与利润门禁…"><ProfitGatePage /></LazyRoute>}
            />
          </Route>
          <Route element={<RequireCapability navigationItemId="listing-online-products-061" />}>
            <Route
              path="publication/readiness"
              element={<LazyRoute label="正在加载刊登准备池…"><ListingReadinessPage /></LazyRoute>}
            />
          </Route>
          <Route
            element={
              <RequireCapability navigationItemId="listing-online-products-062" />
            }
          >
            <Route
              path="platform/products"
              element={
                <LazyRoute label="正在加载平台商品…">
                  <PlatformProductsPage />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            element={
              <RequireCapability navigationItemId="listing-online-products-063" />
            }
          >
            <Route
              path="publication/dry-run"
              element={
                <LazyRoute label="正在加载刊登预检…">
                  <ListingDryRunPage />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            element={
              <RequireCapability navigationItemId="store-operations-069" />
            }
          >
            <Route
              path="store/commerce"
              element={
                <LazyRoute label="正在加载价格、库存与促销观测…">
                  <CommerceObservationPage />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            element={
              <RequireSharedRouteCapability route="orders" />
            }
          >
            <Route
              path="orders"
              element={
                <LazyRoute label="正在加载订单与履约观测…">
                  <FulfillmentPage />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            element={
              <RequireCapability navigationItemId="logistics-fulfillment-086" />
            }
          >
            <Route
              path="fulfillment"
              element={
                <LazyRoute label="正在加载履约工作台…">
                  <FulfillmentPage />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            element={
              <RequireSharedRouteCapability route="finance" />
            }
          >
            <Route
              path="finance"
              element={
                <LazyRoute label="正在加载经营与结算观测…">
                  <FinanceObservationPage />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            element={
              <RequireSharedRouteCapability route="insights" />
            }
          >
            <Route
              path="insights"
              element={
                <LazyRoute label="正在加载店铺洞察…">
                  <InsightObservationPage />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            element={
              <RequireCapability navigationItemId="system-ecosystem-142" />
            }
          >
            <Route
              path="settings/organization"
              element={
                <LazyRoute label="正在加载组织设置…">
                  <OrganizationSettingsPage />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            element={
              <RequireCapability navigationItemId="system-ecosystem-147" />
            }
          >
            <Route
              path="settings/billing"
              element={
                <LazyRoute label="正在加载会员与资源中心…">
                  <BillingOverviewPage initialSection="subscription" />
                </LazyRoute>
              }
            />
            <Route
              path="settings/billing/subscription"
              element={
                <LazyRoute label="正在加载软件订阅…">
                  <BillingOverviewPage initialSection="subscription" />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            element={
              <RequireCapability navigationItemId="system-ecosystem-148" />
            }
          >
            <Route
              path="settings/billing/ai"
              element={
                <LazyRoute label="正在加载 AI 资源…">
                  <BillingOverviewPage initialSection="ai" />
                </LazyRoute>
              }
            />
          </Route>
          <Route
            element={
              <RequireCapability navigationItemId="system-ecosystem-149" />
            }
          >
            <Route
              path="settings/billing/storage"
              element={
                <LazyRoute label="正在加载内容存储…">
                  <BillingOverviewPage initialSection="storage" />
                </LazyRoute>
              }
            />
          </Route>
        </Route>
      </Route>
      <Route
        path="/products/:productId/skus"
        element={<LegacyProductSkusRedirect />}
      />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}

function CapabilityStatusRoute() {
  const { capabilityId = "" } = useParams();
  return <LazyRoute label="正在加载能力定义…"><CapabilityStatusPage capabilityId={capabilityId} /></LazyRoute>;
}

function LegacyProductSkusRedirect() {
  const { productId = "" } = useParams();
  return (
    <Navigate
      to={`/workspace/products/${encodeURIComponent(productId ?? "")}/skus`}
      replace
    />
  );
}

function LegacyWorkspaceRedirect() {
  const queryClient = useQueryClient();
  const location = useLocation();
  const session = queryClient.getQueryData<AuthenticatedUser>(sessionQueryKey);
  const organization =
    session?.organizations?.find(
      (item) => item.id === session.default_organization_id,
    ) ?? session?.organizations?.[0];
  const workspace = organization?.business_spaces[0];
  if (!organization || !workspace) {
    return <Alert type="error" showIcon title="当前账号没有可用组织空间" />;
  }
  const suffix = location.pathname.replace(/^\/workspace/, "");
  return (
    <Navigate
      replace
      to={`/o/${encodeURIComponent(organization.slug)}/w/${encodeURIComponent(
        workspace.slug,
      )}${suffix}${location.search}${location.hash}`}
    />
  );
}
