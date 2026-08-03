import { expect, test, type Page } from "@playwright/test";

import { installP1S02ApiFixture } from "./fixtures/p1s02ApiFixture";

async function login(page: Page) {
  await page.goto("/login");
  await page.getByLabel("邮箱").fill("operator@example.test");
  await page.getByLabel("密码").fill("e2e-only-password");
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page).toHaveURL(/\/o\/controlled-org\/w\/russia-ozon\/imports$/u);
}

const workspace = "/o/controlled-org/w/russia-ozon";

test("P1-S02 从商品建档到 Ozon Dry-run 形成官网可用闭环且零写入 @desktop", async ({ page }) => {
  test.setTimeout(60_000);
  await page.emulateMedia({ reducedMotion: "reduce" });
  const api = await installP1S02ApiFixture(page);
  await login(page);

  await page.goto(`${workspace}/products/intake`);
  await expect(page.getByRole("heading", { name: "商品认领与标准化" })).toBeVisible();
  await expect(page.getByText("真实 1688 收纳袋来源")).toBeVisible();
  await expect(page.getByRole("button", { name: "批量录入自有供应链" })).toBeVisible();

  await page.goto(`${workspace}/products/master`);
  await expect(page.getByRole("heading", { name: "商品生产工作台" })).toBeVisible();
  await expect(page.getByText("旅行收纳袋六件套").first()).toBeVisible();
  await expect(page.getByText("GX-1688-ORGANIZER").first()).toBeVisible();
  await expect(page.getByText("蓝色 / 灰色").first()).toBeVisible();

  await page.goto(`${workspace}/products/sources`);
  await expect(page.getByRole("heading", { name: "货源配对" })).toBeVisible();
  await expect(page.getByText("主货源采购价").first()).toBeVisible();
  await expect(page.getByText("备用货源最低价").first()).toBeVisible();
  await expect(page.getByText("1 项待处理")).toBeVisible();

  await page.goto(`${workspace}/products/mappings`);
  await expect(page.getByRole("heading", { name: "类目与属性" })).toBeVisible();
  await expect(page.getByText("必填属性完成度").first()).toBeVisible();
  await expect(page.getByText("ozon-live-v1")).toBeVisible();

  await page.goto(`${workspace}/content/drafts?productId=00000000-0000-0000-0000-000000001001`);
  await expect(page.getByRole("heading", { name: "俄语内容工作台" })).toBeVisible();
  await expect(page.getByText("版本对比")).toBeVisible();
  await expect(page.getByText("全部内容版本")).toBeVisible();

  await page.goto(`${workspace}/content/images?productId=00000000-0000-0000-0000-000000001001`);
  await expect(page.getByRole("heading", { name: "AI 图片工坊" })).toBeVisible();
  await expect(page.getByText("失败恢复队列")).toBeVisible();
  await expect(page.getByText("图片版本画廊")).toBeVisible();

  await page.goto(`${workspace}/pricing/simulator`);
  await expect(page.getByRole("heading", { name: "利润模拟" })).toBeVisible();
  await expect(page.getByText("费率与物流场景")).toBeVisible();
  await page.getByLabel("标准 SKU").click();
  await page.getByText(/GX-1688-ORGANIZER \/ GX-ORG-BLUE/u).click();
  await page.getByRole("button", { name: "计算并保存定价快照" }).click();
  await expect(page.getByText("成本瀑布")).toBeVisible();
  await expect(page.getByText("预计利润")).toBeVisible();

  await page.goto(`${workspace}/pricing/gates`);
  await expect(page.getByRole("heading", { name: "价格与利润门禁" })).toBeVisible();
  await expect(page.getByText("低利润处置队列")).toBeVisible();

  await page.goto(`${workspace}/publication/readiness`);
  await expect(page.getByRole("heading", { name: "刊登准备池" })).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "依赖版本快照" })).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "冻结摘要" })).toBeVisible();

  await page.goto(`${workspace}/publication/dry-run`);
  await expect(page.getByRole("heading", { name: "刊登校验与 Dry-run" })).toBeVisible();
  await expect(page.getByText("生产写入硬门禁已启用 · Ozon 写接口调用 0 次")).toBeVisible();
  await page.getByRole("button", { name: /选\s*择/u }).click();
  await page.getByLabel("测试店铺").fill("ozon-test");
  await page.getByRole("button", { name: "运行字段级 Dry-run" }).click();
  await expect(page.getByText("3. 字段级校验结果")).toBeVisible();
  await expect(page.getByText("Ozon 写接口调用 0 次").last()).toBeVisible();
  await expect(page.getByText("READY")).toBeVisible();

  api.assertNoUnexpectedRequests();
});

test("P1-S02-T08 自动化商品生产工作台保留来源并生成可编辑目标市场版本 @desktop", async ({ page }) => {
  test.setTimeout(60_000);
  await page.emulateMedia({ reducedMotion: "reduce" });
  const api = await installP1S02ApiFixture(page);
  await login(page);

  await page.setViewportSize({ width: 1280, height: 600 });
  await page.goto(`${workspace}/products/master`);
  await expect(page.getByRole("heading", { name: "商品生产工作台" })).toBeVisible();
  await expect(page.getByRole("table")).toBeVisible();
  const workflowNavigation = page.getByRole("navigation", { name: "商品生产流程" });
  await page.evaluate(() => window.scrollTo(0, 500));
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(100);
  const stickyBox = await workflowNavigation.boundingBox();
  expect(stickyBox).not.toBeNull();
  expect(stickyBox?.y ?? 0).toBeGreaterThanOrEqual(78);
  expect(stickyBox?.y ?? Infinity).toBeLessThanOrEqual(84);
  await page.getByText("旅行收纳袋六件套").first().click();

  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByRole("tab", { name: /目标市场内容与图片/u }).click();
  await expect(page.getByText("来源图片（保留，不会被生成图覆盖）")).toBeVisible();
  await page.getByRole("button", { name: /自动生成俄罗斯市场内容/u }).click();
  await expect(page.getByRole("textbox", { name: /自动生成的俄语标题/u })).toHaveValue("Набор дорожных органайзеров");
  await expect(page.getByText(/IMAGE_GENERATION.*QUEUED/u)).toBeVisible();

  await page.getByRole("tab", { name: /利润与定价/u }).click();
  await page.getByText(/正式定价配置中心/u).click();
  await expect(page.getByRole("button", { name: "保存组织定价模板" })).toBeVisible();
  await expect(page.getByRole("button", { name: "新增物流报价线路" })).toBeVisible();
  await expect(page.getByRole("button", { name: "保存 SKU 覆盖" })).toBeVisible();

  api.assertNoUnexpectedRequests();
});
