import { expect, test, type Page } from "@playwright/test";

import { installManagementApiFixtures } from "./fixtures/api-fixtures";
import manifest from "./fixtures/valid-import-manifest.json" with {
  type: "json",
};

async function login(page: Page) {
  await page.goto("/login");
  await page.getByLabel("邮箱").fill("operator@example.test");
  await page.getByLabel("密码").fill("e2e-only-password");
  await page.getByRole("button", { name: "登录" }).click();
  await expect(
    page.getByRole("heading", { name: "自有商品导入" }),
  ).toBeVisible();
}

test("登录到导入、SKU 单项与批量、409 差异和审计形成完整中文管理流程 @desktop", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const api = await installManagementApiFixtures(page);
  const consoleErrors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") {
      consoleErrors.push(message.text());
    }
  });
  const pageErrors: string[] = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));

  await login(page);
  await expect(page).toHaveTitle("光序 ERP");
  await expect(page).toHaveURL(
    /\/o\/controlled-org\/w\/russia-ozon\/imports$/u,
  );
  await page.getByRole("button", { name: "新建自有商品导入" }).click();
  await expect(
    page.getByRole("dialog", { name: "新建自有商品导入" }),
  ).toBeVisible();
  await page.getByLabel("选择商品清单 JSON").setInputFiles({
    name: "manifest.json",
    mimeType: "application/json",
    buffer: Buffer.from(JSON.stringify(manifest)),
  });
  await page.getByLabel("选择商品素材文件").setInputFiles({
    name: "asset-test.jpg",
    mimeType: "image/jpeg",
    buffer: Buffer.from("asset"),
  });
  await page.getByRole("button", { name: "开始导入" }).click();
  await expect(page.getByText("受控测试商品")).toBeVisible();
  await expect(page.getByText("已成功")).toBeVisible();
  const importTable = page.locator(".ant-table").first();
  const headerCell = importTable.locator(".ant-table-thead th").first();
  const dataCell = importTable
    .locator(".ant-table-tbody tr td:visible")
    .first();
  await expect(headerCell).toHaveCSS("background-color", "rgb(243, 246, 248)");
  await expect(headerCell).toHaveCSS("color", "rgb(38, 53, 74)");
  const normalCellColors = await dataCell.evaluate((element) => {
    let ancestor: Element | null = element;
    let backgroundColor = "rgba(0, 0, 0, 0)";
    while (ancestor) {
      backgroundColor = getComputedStyle(ancestor).backgroundColor;
      if (
        backgroundColor !== "rgba(0, 0, 0, 0)" &&
        backgroundColor !== "transparent"
      ) {
        break;
      }
      ancestor = ancestor.parentElement;
    }
    return {
      backgroundColor,
      color: getComputedStyle(element).color,
    };
  });
  expect(normalCellColors).toEqual({
    backgroundColor: "rgb(255, 255, 255)",
    color: "rgb(20, 32, 51)",
  });
  await dataCell.hover();
  await expect(dataCell).toHaveCSS("background-color", "rgb(255, 244, 239)");
  await page
    .getByRole("button", { name: "查看审计 受控测试商品" })
    .click();
  const importAudit = page.getByRole("dialog", {
    name: "审计记录 · 受控测试商品",
  });
  await expect(importAudit.getByText("创建导入任务")).toBeVisible();
  await expect(importAudit.getByText("确认导入任务")).toBeVisible();
  await importAudit.getByRole("button", { name: "关闭" }).click();
  const skuConfigurationLink = page.getByRole("link", { name: "配置 SKU" });
  await expect(skuConfigurationLink).toHaveAttribute(
    "href",
    "/o/controlled-org/w/russia-ozon/products/00000000-0000-0000-0000-000000000401/skus",
  );
  await skuConfigurationLink.click();
  await expect(page).toHaveURL(
    /\/o\/controlled-org\/w\/russia-ozon\/products\/00000000-0000-0000-0000-000000000401\/skus$/u,
  );

  await expect(
    page.getByRole("heading", { name: "SKU 制作配置" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "配置 蓝色款" }).click();
  let editor = page.getByRole("dialog", { name: "配置蓝色款" });
  await editor.getByRole("radio", { name: "需要制作", exact: true }).check();
  await editor.getByLabel("主图数量").fill("1");
  await editor.getByRole("button", { name: "保存此 SKU" }).click();
  await expect(page.getByText("有未保存的 SKU 草稿")).toHaveCount(0);

  await page.getByRole("button", { name: "配置 红色款" }).click();
  editor = page.getByRole("dialog", { name: "配置红色款" });
  await editor.getByRole("radio", { name: "需要制作", exact: true }).check();
  await editor.getByLabel("主图数量").fill("2");
  await editor.getByRole("button", { name: "完成编辑" }).click();
  await page
    .getByRole("row", { name: /红色款/u })
    .getByRole("checkbox")
    .check();
  await page.getByRole("button", { name: "保存已选草稿" }).click();
  await expect(
    page.getByText(/分组顺序保存结果：成功 1/u),
  ).toBeVisible();

  await page.getByRole("button", { name: "配置 蓝色款" }).click();
  editor = page.getByRole("dialog", { name: "配置蓝色款" });
  await editor.getByLabel("主图数量").fill("3");
  await editor.getByRole("button", { name: "保存此 SKU" }).click();
  const conflict = page.getByRole("dialog", {
    name: "SKU 配置并发冲突",
  });
  await expect(conflict.getByText(/本地草稿：3；服务器：1/u)).toBeVisible();
  await conflict.getByRole("button", { name: "使用服务器值" }).click();

  await page.getByRole("button", { name: "查看审计 蓝色款" }).click();
  const audit = page.getByRole("dialog", {
    name: "审计记录 · 蓝色款",
  });
  await expect(audit.getByText("更新制作配置")).toBeVisible();
  await audit.getByRole("button", { name: "关闭" }).click();

  expect(await page.evaluate(() => localStorage.length)).toBe(0);
  expect(await page.evaluate(() => sessionStorage.length)).toBe(0);
  const expectedHandledConflictErrors = consoleErrors.filter((message) =>
    message.includes("status of 409"),
  );
  const unexpectedConsoleErrors = consoleErrors.filter(
    (message) => !message.includes("status of 409"),
  );
  expect(expectedHandledConflictErrors).toHaveLength(1);
  expect(unexpectedConsoleErrors).toEqual([]);
  expect(pageErrors).toEqual([]);
  api.assertNoUnexpectedRequests();
});

test("窄视口支持键盘导航和中文可访问名称且 reduced-motion 生效 @narrow", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const api = await installManagementApiFixtures(page);
  await login(page);
  expect(
    await page.evaluate(
      () => matchMedia("(prefers-reduced-motion: reduce)").matches,
    ),
  ).toBe(true);
  await expect(page.locator('[data-testid="magic-card"]').first()).toHaveAttribute(
    "data-motion",
    "disabled",
  );
  const navigationToggle = page.getByRole("button", { name: "展开导航" });
  expect(
    await navigationToggle.evaluate((element) => {
      const shell = element.closest(".gx-app-shell");
      return shell ? getComputedStyle(shell).transitionDuration : null;
    }),
  ).toBe("0s");
  for (let step = 0; step < 10; step += 1) {
    if (await navigationToggle.evaluate((element) => element === document.activeElement)) {
      break;
    }
    await page.keyboard.press("Tab");
  }
  await expect(navigationToggle).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("navigation", { name: "ERP 主导航" })).toBeVisible();
  await expect(
    page.getByRole("button", { name: "新建自有商品导入" }),
  ).toBeVisible();
  api.assertNoUnexpectedRequests();
});

test("应用壳六个顶部业务域与侧边导航联动且上下文保持只读 @desktop", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1920, height: 1080 });
  const api = await installManagementApiFixtures(page);
  await login(page);

  const topNavigation = page.getByRole("navigation", { name: "ERP 顶部业务域" });
  const topDomains = ["首页", "产品", "运营", "履约", "AI工作台", "数据"];
  await expect(topNavigation.getByRole("link")).toHaveCount(topDomains.length);
  for (const name of topDomains) {
    await expect(topNavigation.getByRole("link", { name })).toBeVisible();
  }
  await expect(topNavigation.getByRole("link", { name: "产品" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  const productNavigation = page.getByRole("navigation", { name: "ERP 主导航" });
  const productEntries = ["选品", "采集", "候选商品", "标准商品", "内容", "定价", "发布"];
  await expect(productNavigation.locator(".gx-nav-item")).toHaveCount(productEntries.length);
  for (const name of productEntries) {
    await expect(productNavigation.getByText(name, { exact: true })).toBeVisible();
  }
  await expect(page.getByText("进阶工具", { exact: true })).toHaveCount(0);
  await expect(page.getByText("规划功能", { exact: true })).toHaveCount(0);
  await expect(page.getByText("商品中心", { exact: true })).toHaveCount(0);
  await expect(page.getByText("货源中心", { exact: true })).toHaveCount(0);

  await page.goto("/o/controlled-org/w/russia-ozon/capabilities/source-hub-027");
  await expect(
    topNavigation.getByRole("link", { name: "AI工作台" }),
  ).toHaveAttribute(
    "aria-current",
    "page",
  );
  await expect(page.getByRole("heading", { name: "来源素材与证据" })).toBeVisible();
  const aiNavigation = page.getByRole("navigation", { name: "ERP 主导航" });
  const aiEntries = ["自动采集", "内容生成", "定价", "刊登", "同步", "异常策略"];
  await expect(aiNavigation.locator(".gx-nav-item")).toHaveCount(aiEntries.length);
  for (const name of aiEntries) {
    await expect(aiNavigation.getByText(name, { exact: true })).toBeVisible();
  }
  await expect(page).toHaveURL(/\/capabilities\/source-hub-027$/u);

  await expect(page.getByLabel("组织上下文")).toHaveAttribute(
    "aria-readonly",
    "true",
  );
  await expect(page.getByLabel("业务空间上下文")).toHaveText(/俄罗斯 \/ Ozon/u);
  await expect(page.getByLabel("平台上下文")).toHaveText("Ozon");
  await expect(page.getByLabel("更多平台（规划）")).toHaveAttribute(
    "aria-readonly",
    "true",
  );

  const sidebar = page.locator(".gx-sidebar");
  expect(
    await sidebar.evaluate((element) => {
      const style = getComputedStyle(element);
      return {
        height: style.height,
        position: style.position,
        top: style.top,
      };
    }),
  ).toEqual({
    height: "1012px",
    position: "sticky",
    top: "68px",
  });

  await page.evaluate(() => window.scrollTo(0, 800));
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
  const headerBox = await page.locator(".gx-header").boundingBox();
  const stickySidebarBox = await sidebar.boundingBox();
  expect(Math.round(headerBox?.y ?? -1)).toBe(0);
  expect(Math.round(stickySidebarBox?.y ?? -1)).toBe(68);

  await page.getByRole("button", { name: "折叠导航" }).click();
  const visibleIconNames = await page
    .getByRole("navigation", { name: "ERP 主导航" })
    .locator(".gx-nav-item svg")
    .evaluateAll((icons) =>
      icons.map((icon) =>
        [...icon.classList].find((className) => className.startsWith("lucide-")),
      ),
    );
  expect(new Set(visibleIconNames).size).toBe(visibleIconNames.length);
  await expect(page.getByRole("link", { name: /自动采集/u })).toHaveAttribute(
    "title",
    "自动采集（部分可用）",
  );
  api.assertNoUnexpectedRequests();
});

test("320px 视口可从最左侧访问首页和产品域 @desktop", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  const api = await installManagementApiFixtures(page);
  await login(page);

  await expect.poll(
    () => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
  ).toBe(true);

  const topNavigation = page.getByRole("navigation", { name: "ERP 顶部业务域" });
  const scrollContainer = topNavigation.locator(":scope > div");
  await scrollContainer.evaluate((element) => {
    element.scrollLeft = 0;
  });

  const home = topNavigation.getByRole("link", { name: "首页" });
  await expect(home).toBeInViewport();
  await topNavigation.getByRole("link", { name: "产品" }).scrollIntoViewIfNeeded();
  await expect(topNavigation.getByRole("link", { name: "产品" })).toBeInViewport();

  await page.getByRole("button", { name: "展开导航" }).click();
  const lastProductEntry = page
    .getByRole("navigation", { name: "ERP 主导航" })
    .locator(".gx-nav-item")
    .last();
  await lastProductEntry.scrollIntoViewIfNeeded();
  await expect(lastProductEntry).toContainText("发布");
  await expect(lastProductEntry).toBeVisible();
  await expect.poll(
    () => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
  ).toBe(true);

  await page.getByRole("button", { name: "账户与组织管理" }).click();
  await expect(page.getByRole("dialog", { name: "账户与组织管理" })).toBeVisible();
  await expect.poll(
    () => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
  ).toBe(true);
  await page.keyboard.press("Escape");
  api.assertNoUnexpectedRequests();
});

test("官网在宽屏视口扩展页面框架而非锁定为窄版 @desktop", async ({ page }) => {
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.goto("/");

  const hero = page.locator(".gx-public-hero");
  await expect(hero).toBeVisible();
  expect((await hero.boundingBox())?.width).toBeGreaterThan(1700);

  await page.setViewportSize({ width: 2560, height: 1440 });
  expect((await hero.boundingBox())?.width).toBeGreaterThan(2100);
  expect(
    await page.evaluate(() => document.body.scrollWidth <= window.innerWidth),
  ).toBe(true);
});

test("页面隐藏时暂停轮询，恢复可见后立即刷新 @desktop", async ({
  page,
}) => {
  await page.addInitScript(() => {
    let visibility: DocumentVisibilityState = "visible";
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      get: () => visibility,
    });
    (
      window as unknown as {
        __setTestVisibility: (state: DocumentVisibilityState) => void;
      }
    ).__setTestVisibility = (state) => {
      visibility = state;
      document.dispatchEvent(new Event("visibilitychange"));
    };
  });
  await page.clock.install();
  const api = await installManagementApiFixtures(page, {
    initialImportStatus: "QUEUED",
  });
  await login(page);
  const initialCount = api.listRequestCount();
  await page.clock.fastForward(2_000);
  await expect.poll(api.listRequestCount).toBeGreaterThan(initialCount);

  await page.clock.fastForward(30_001);
  const backedOffVisibleCount = api.listRequestCount();
  await page.evaluate(() => {
    (
      window as unknown as {
        __setTestVisibility: (state: DocumentVisibilityState) => void;
      }
    ).__setTestVisibility("hidden");
  });
  const hiddenCount = api.listRequestCount();
  await page.clock.fastForward(10_000);
  expect(api.listRequestCount()).toBe(hiddenCount);
  await page.evaluate(() => {
    (
      window as unknown as {
        __setTestVisibility: (state: DocumentVisibilityState) => void;
      }
    ).__setTestVisibility("visible");
  });
  await expect.poll(api.listRequestCount).toBeGreaterThan(hiddenCount);
  const visibleRefreshCount = api.listRequestCount();
  await page.clock.fastForward(4_500);
  expect(api.listRequestCount()).toBe(visibleRefreshCount);
  await page.clock.fastForward(500);
  await expect.poll(api.listRequestCount).toBeGreaterThan(visibleRefreshCount);
  expect(visibleRefreshCount).toBeGreaterThan(backedOffVisibleCount);
  api.assertNoUnexpectedRequests();
});

test("账户管理网关与作业侧栏按业务对象分层 @desktop", async ({ page }) => {
  await page.setViewportSize({ width: 1920, height: 1080 });
  const api = await installManagementApiFixtures(page);
  await login(page);

  const trigger = page.getByRole("button", { name: "账户与组织管理" });
  await trigger.click();
  const panel = page.getByRole("dialog", { name: "账户与组织管理" });
  await expect(panel).toBeVisible();
  await expect(panel.getByText("受控测试组织")).toBeVisible();
  await expect(panel.getByText("俄罗斯 / Ozon")).toBeVisible();
  await expect(
    panel.getByRole("link", { name: /成员与邀请/u }),
  ).toHaveAttribute(
    "href",
    "/o/controlled-org/w/russia-ozon/settings/organization",
  );
  await expect(panel.getByRole("link", { name: /软件订阅/u })).toHaveAttribute(
    "href",
    "/o/controlled-org/w/russia-ozon/settings/billing/subscription",
  );
  await expect(panel.getByText("集成与开放", { exact: true })).toBeVisible();
  await expect(panel.getByText("安全、数据与支持", { exact: true })).toBeVisible();
  await expect(panel).toHaveCSS("background-color", "rgb(255, 255, 255)");

  await page.keyboard.press("Escape");
  await expect(panel).toHaveCount(0);
  await expect(trigger).toBeFocused();

  await trigger.click();
  await page
    .getByRole("dialog", { name: "账户与组织管理" })
    .getByRole("link", { name: /成员与邀请/u })
    .click();
  await expect(page).toHaveURL(
    /\/o\/controlled-org\/w\/russia-ozon\/settings\/organization$/u,
  );
  const topNavigation = page.getByRole("navigation", { name: "ERP 顶部业务域" });
  await expect(topNavigation.locator('a[aria-current="page"]')).toHaveCount(0);
  await expect(page.getByRole("navigation", { name: "ERP 主导航" })).toHaveCount(0);
  const managementNavigation = page.getByRole("navigation", {
    name: "账户与组织管理导航",
  });
  await expect(managementNavigation.getByText("组织资料")).toBeVisible();
  await expect(managementNavigation.getByText("软件订阅")).toBeVisible();
  await expect(managementNavigation.getByText("实体审计记录")).toBeVisible();
  await expect(managementNavigation.getByText("审批规则")).toHaveCount(0);

  await page.goBack();
  await expect(page).toHaveURL(
    /\/o\/controlled-org\/w\/russia-ozon\/imports$/u,
  );
  await expect(topNavigation.getByRole("link", { name: "产品" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  await expect(page.getByRole("navigation", { name: "ERP 主导航" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "账户与组织管理导航" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: /采集/u })).toHaveAttribute(
    "aria-current",
    "page",
  );
  api.assertNoUnexpectedRequests();
});

test("账户管理网关在窄视口使用不溢出的固定抽屉 @narrow", async ({ page }) => {
  const api = await installManagementApiFixtures(page);
  await login(page);

  const trigger = page.getByRole("button", { name: "账户与组织管理" });
  await trigger.click();
  const panel = page.getByRole("dialog", { name: "账户与组织管理" });
  await expect(panel).toBeVisible();
  await expect(panel).toHaveAttribute("aria-modal", "true");
  await expect(panel).toHaveCSS("position", "fixed");

  const panelBox = await panel.boundingBox();
  const viewport = page.viewportSize();
  expect(panelBox).not.toBeNull();
  expect(viewport).not.toBeNull();
  expect(Math.round(panelBox?.x ?? -1)).toBe(0);
  expect(Math.round(panelBox?.width ?? -1)).toBe(viewport?.width);
  expect((panelBox?.height ?? Infinity) <= (viewport?.height ?? 0)).toBe(true);

  await page.keyboard.press("Escape");
  await expect(panel).toHaveCount(0);
  await expect(trigger).toBeFocused();
  api.assertNoUnexpectedRequests();
});
