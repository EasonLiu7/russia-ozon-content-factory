import { expect, test } from "@playwright/test";

const appUrl = process.env.PUBLIC_APP_URL;
const betaUrl = process.env.PUBLIC_BETA_URL;
const expectedSha = process.env.PUBLIC_GIT_SHA;
const ownerEmail = process.env.PUBLIC_OWNER_EMAIL;
const ownerPassword = process.env.PUBLIC_OWNER_PASSWORD;

test.describe("P0-S02 公网 SaaS 验收 @public", () => {
  test.skip(
    !appUrl || !betaUrl || !expectedSha,
    "仅在显式提供公网入口和固定 Git SHA 时运行",
  );

  test("四通道中的 app 固定构建，beta 不暴露客户 API", async ({
    request,
  }) => {
    const build = await request.get(`${appUrl}/api/v1/meta/build`);
    expect(build.ok()).toBeTruthy();
    await expect(build.json()).resolves.toMatchObject({ git_sha: expectedSha });

    const betaApi = await request.get(`${betaUrl}/api/v1/health`);
    expect(betaApi.status()).toBe(404);
  });

  test("邀请制账号可登录并在刷新后保留组织工作区", async ({ page }) => {
    test.skip(
      !ownerEmail || !ownerPassword,
      "未向验收进程提供一次性邀请账号",
    );

    await page.goto(`${appUrl}/login`);
    await page.getByLabel(/邮箱/u).fill(ownerEmail!);
    await page.getByLabel(/密码/u).fill(ownerPassword!);
    await page.getByRole("button", { name: /登录/u }).click();
    await expect(page).toHaveURL(/\/o\/[^/]+\/w\/[^/]+/u);

    const beforeRefresh = page.url();
    await page.reload();
    await expect(page).toHaveURL(beforeRefresh);
    await expect(page.getByText("光序 ERP", { exact: false }).first()).toBeVisible();

    await page.getByRole("button", { name: "账户菜单" }).click();
    await page.getByRole("button", { name: /退出/u }).click();
    await expect(page).toHaveURL(/\/login/u);
  });
});
