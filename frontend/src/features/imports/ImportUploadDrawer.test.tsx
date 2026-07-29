import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ImportUploadDrawer } from "./ImportUploadDrawer";
import {
  runImportUploadWorkflow,
  type RunImportUploadWorkflowInput,
} from "./uploadWorkflow";

const nativeGetComputedStyle = window.getComputedStyle.bind(window);

vi.mock("./uploadWorkflow", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./uploadWorkflow")>();
  return {
    ...actual,
    runImportUploadWorkflow: vi.fn(),
  };
});

const manifestValue = {
  schema_version: "1.1",
  source: {
    platform: "1688",
    product_url: "https://detail.1688.com/offer/123.html",
    supplier_product_id: "123",
    captured_at: "2026-07-27T00:00:00Z",
  },
  product: { title_zh: "测试商品" },
  skus: [
    {
      attributes: [{ name_zh: "颜色", value_zh: "蓝色" }],
      asset_client_ids: ["asset-1"],
    },
  ],
  assets: [
    {
      client_id: "asset-1",
      kind: "product_image",
      filename: "asset.jpg",
      sha256:
        "d59386e0ae435e292fbe0ebcdb954b75ed5fb3922091277cb19f798fc5d50718",
      content_type: "image/jpeg",
      byte_size: 5,
    },
  ],
};

function selectedFiles() {
  return {
    asset: new File(["asset"], "asset.jpg", { type: "image/jpeg" }),
    manifest: new File(
      [JSON.stringify(manifestValue)],
      "manifest.json",
      { type: "application/json" },
    ),
  };
}

function chooseRequiredFiles() {
  const { asset, manifest } = selectedFiles();
  fireEvent.change(screen.getByLabelText("选择商品清单 JSON"), {
    target: { files: [manifest] },
  });
  fireEvent.change(screen.getByLabelText("选择商品素材文件"), {
    target: { files: [asset] },
  });
}

beforeEach(() => {
  vi.spyOn(window, "getComputedStyle").mockImplementation((element) =>
    nativeGetComputedStyle(element),
  );
});

afterEach(() => {
  vi.clearAllMocks();
  vi.restoreAllMocks();
  localStorage.clear();
  sessionStorage.clear();
});

describe("ImportUploadDrawer", () => {
  it("aborts an in-flight workflow and clears file and manifest state on close", async () => {
    const user = userEvent.setup();
    let capturedSignal: AbortSignal | undefined;
    vi.mocked(runImportUploadWorkflow).mockImplementation(
      ({ signal }: RunImportUploadWorkflowInput) =>
        new Promise((resolve) => {
          capturedSignal = signal;
          signal?.addEventListener(
            "abort",
            () => resolve({ stage: "CANCELLED" }),
            { once: true },
          );
        }),
    );

    function Harness() {
      const [open, setOpen] = useState(true);
      return (
        <>
          <button type="button" onClick={() => setOpen(true)}>
            再次打开
          </button>
          <ImportUploadDrawer
            open={open}
            onClose={() => setOpen(false)}
            onCompleted={vi.fn()}
          />
        </>
      );
    }

    render(<Harness />);
    expect(
      screen.getByText("当前仅支持 1688 清单 v1.1 授权资料与配套素材"),
    ).toBeVisible();
    expect(
      screen.getByText(/不是网页采集入口.*不得包含 Cookie、Token/u),
    ).toBeVisible();
    chooseRequiredFiles();
    expect(screen.getByText("manifest.json")).toBeInTheDocument();
    expect(screen.getByText("asset.jpg")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "开始导入" }));
    await waitFor(() =>
      expect(runImportUploadWorkflow).toHaveBeenCalledTimes(1),
    );
    expect(capturedSignal?.aborted).toBe(false);

    await user.click(screen.getByRole("button", { name: "取消" }));
    expect(capturedSignal?.aborted).toBe(true);

    await user.click(screen.getByRole("button", { name: "再次打开" }));
    expect(screen.getByRole("button", { name: "开始导入" })).toBeDisabled();
    expect(screen.queryByText("manifest.json")).not.toBeInTheDocument();
    expect(screen.queryByText("asset.jpg")).not.toBeInTheDocument();
    expect(localStorage).toHaveLength(0);
    expect(sessionStorage).toHaveLength(0);
  });

  it("aborts on unmount and never leaves the operation identity in persistent storage", async () => {
    const user = userEvent.setup();
    let capturedSignal: AbortSignal | undefined;
    vi.mocked(runImportUploadWorkflow).mockImplementation(
      ({ signal }: RunImportUploadWorkflowInput) =>
        new Promise((resolve) => {
          capturedSignal = signal;
          signal?.addEventListener(
            "abort",
            () => resolve({ stage: "CANCELLED" }),
            { once: true },
          );
        }),
    );
    const { unmount } = render(
      <ImportUploadDrawer
        open
        onClose={vi.fn()}
        onCompleted={vi.fn()}
      />,
    );
    chooseRequiredFiles();
    await user.click(screen.getByRole("button", { name: "开始导入" }));
    await waitFor(() =>
      expect(runImportUploadWorkflow).toHaveBeenCalledTimes(1),
    );

    unmount();

    expect(capturedSignal?.aborted).toBe(true);
    expect(localStorage).toHaveLength(0);
    expect(sessionStorage).toHaveLength(0);
  });

  it("runs the real preflight boundary and clears selected files after completion", async () => {
    const user = userEvent.setup();
    const onCompleted = vi.fn();
    vi.mocked(runImportUploadWorkflow).mockImplementation(
      async (input: RunImportUploadWorkflowInput) => {
        await input.preflight(input.signal ?? new AbortController().signal);
        return {
          stage: "COMPLETED",
          importId: "import-safe-123",
          importStatus: "QUEUED",
        };
      },
    );

    render(
      <ImportUploadDrawer
        open
        onClose={vi.fn()}
        onCompleted={onCompleted}
      />,
    );
    chooseRequiredFiles();
    await user.click(screen.getByRole("button", { name: "开始导入" }));

    await waitFor(() =>
      expect(onCompleted).toHaveBeenCalledWith("import-safe-123"),
    );
    expect(screen.getByRole("button", { name: "开始导入" })).toBeDisabled();
    expect(screen.queryByText("manifest.json")).not.toBeInTheDocument();
    expect(screen.queryByText("asset.jpg")).not.toBeInTheDocument();
  });
});
