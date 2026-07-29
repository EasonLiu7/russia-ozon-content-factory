import {
  Alert,
  Button,
  Drawer,
  Flex,
  Progress,
  Space,
  Typography,
} from "antd";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
} from "react";

import { MagicCard } from "@/components/magicui/magic-card";

import {
  ImportPreflightError,
  parseManifestCandidate,
  preflightImportFiles,
} from "./manifest";
import type { ImportManifestCandidate } from "./types";
import {
  runImportUploadWorkflow,
  type ImportUploadWorkflowSnapshot,
  type SanitizedWorkflowError,
} from "./uploadWorkflow";

const STAGE_LABELS: Readonly<
  Record<ImportUploadWorkflowSnapshot["stage"], string>
> = {
  PREFLIGHT: "正在核对清单与素材",
  CREATING_BATCH: "正在创建上传批次",
  UPLOADING: "正在上传素材",
  CONFIRMING_UPLOAD: "正在确认上传完整性",
  CREATING_IMPORT: "正在创建自有商品导入任务",
  CONFIRMING_IMPORT: "正在确认自有商品导入任务",
  COMPLETED: "自有商品导入任务已创建",
  FAILED: "自有商品导入创建失败",
  CANCELLED: "操作已取消",
};

const STAGE_PROGRESS: Readonly<
  Record<ImportUploadWorkflowSnapshot["stage"], number>
> = {
  PREFLIGHT: 10,
  CREATING_BATCH: 25,
  UPLOADING: 45,
  CONFIRMING_UPLOAD: 65,
  CREATING_IMPORT: 80,
  CONFIRMING_IMPORT: 90,
  COMPLETED: 100,
  FAILED: 100,
  CANCELLED: 0,
};

interface ImportUploadDrawerProps {
  open: boolean;
  onClose(): void;
  onCompleted(importId: string): void;
}

function abortError(): DOMException {
  return new DOMException("The operation was aborted.", "AbortError");
}

function readFileText(file: File, signal: AbortSignal): Promise<string> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) {
      reject(abortError());
      return;
    }
    const reader = new FileReader();
    let settled = false;
    const finish = (callback: () => void) => {
      if (settled) {
        return;
      }
      settled = true;
      signal.removeEventListener("abort", handleAbort);
      callback();
    };
    const handleAbort = () => {
      if (reader.readyState === FileReader.LOADING) {
        reader.abort();
      }
      finish(() => reject(abortError()));
    };
    reader.addEventListener(
      "load",
      () => finish(() => resolve(String(reader.result ?? ""))),
      { once: true },
    );
    reader.addEventListener(
      "error",
      () => finish(() => reject(new Error("MANIFEST_READ_FAILED"))),
      { once: true },
    );
    reader.addEventListener("abort", handleAbort, { once: true });
    signal.addEventListener("abort", handleAbort, { once: true });
    reader.readAsText(file);
  });
}

function supplierProductId(manifest: ImportManifestCandidate): string {
  const candidate = manifest.source.supplier_product_id;
  if (typeof candidate !== "string" || candidate.trim().length === 0) {
    throw new ImportPreflightError("MANIFEST_REQUIRED_FIELD_MISSING");
  }
  return candidate;
}

function safeDrawerError(error: unknown): SanitizedWorkflowError {
  if (error instanceof ImportPreflightError) {
    return { code: error.code, message: error.message };
  }
  if (
    (error instanceof DOMException || error instanceof Error) &&
    error.name === "AbortError"
  ) {
    return { code: "CANCELLED", message: "操作已取消" };
  }
  return {
    code: "IMPORT_PREPARATION_FAILED",
    message: "无法读取所选清单，请重新选择后再试",
  };
}

export function ImportUploadDrawer({
  onClose,
  onCompleted,
  open,
}: ImportUploadDrawerProps) {
  const [assetFiles, setAssetFiles] = useState<readonly File[]>([]);
  const [error, setError] = useState<SanitizedWorkflowError | null>(null);
  const [manifestFile, setManifestFile] = useState<File | null>(null);
  const [stage, setStage] =
    useState<ImportUploadWorkflowSnapshot["stage"]>("PREFLIGHT");
  const [submitting, setSubmitting] = useState(false);
  const abortControllerRef = useRef<AbortController | null>(null);
  const assetInputRef = useRef<HTMLInputElement | null>(null);
  const manifestInputRef = useRef<HTMLInputElement | null>(null);
  const runTokenRef = useRef(0);

  const clearSensitiveState = useCallback(() => {
    setAssetFiles([]);
    setManifestFile(null);
    setError(null);
    setStage("PREFLIGHT");
    if (assetInputRef.current) {
      assetInputRef.current.value = "";
    }
    if (manifestInputRef.current) {
      manifestInputRef.current.value = "";
    }
  }, []);

  const cancelAndClear = useCallback(() => {
    runTokenRef.current += 1;
    abortControllerRef.current?.abort();
    abortControllerRef.current = null;
    setSubmitting(false);
    clearSensitiveState();
  }, [clearSensitiveState]);

  useEffect(() => {
    if (!open) {
      cancelAndClear();
    }
  }, [cancelAndClear, open]);

  useEffect(
    () => () => {
      runTokenRef.current += 1;
      abortControllerRef.current?.abort();
      abortControllerRef.current = null;
      if (assetInputRef.current) {
        assetInputRef.current.value = "";
      }
      if (manifestInputRef.current) {
        manifestInputRef.current.value = "";
      }
    },
    [],
  );

  const handleClose = () => {
    cancelAndClear();
    onClose();
  };

  const handleManifest = (event: ChangeEvent<HTMLInputElement>) => {
    setError(null);
    setManifestFile(event.target.files?.[0] ?? null);
  };

  const handleAssets = (event: ChangeEvent<HTMLInputElement>) => {
    setError(null);
    setAssetFiles(Array.from(event.target.files ?? []));
  };

  const handleSubmit = async () => {
    if (!manifestFile || assetFiles.length === 0 || submitting) {
      return;
    }
    const runToken = runTokenRef.current + 1;
    runTokenRef.current = runToken;
    const controller = new AbortController();
    abortControllerRef.current?.abort();
    abortControllerRef.current = controller;
    setSubmitting(true);
    setError(null);
    setStage("PREFLIGHT");
    let manifestText: string | null = null;
    let manifest: ImportManifestCandidate | null = null;

    try {
      manifestText = await readFileText(manifestFile, controller.signal);
      manifest = parseManifestCandidate(manifestText);
      const result = await runImportUploadWorkflow({
        supplierProductId: supplierProductId(manifest),
        manifest,
        preflight: (signal) =>
          preflightImportFiles(manifest!, assetFiles, { signal }),
        signal: controller.signal,
        onTransition: (snapshot) => {
          if (runTokenRef.current !== runToken) {
            return;
          }
          setStage(snapshot.stage);
          setError(snapshot.stage === "FAILED" ? snapshot.error : null);
        },
      });
      if (runTokenRef.current !== runToken) {
        return;
      }
      if (result.stage === "COMPLETED") {
        clearSensitiveState();
        setStage("COMPLETED");
        onCompleted(result.importId);
      } else if (result.stage === "FAILED") {
        setStage("FAILED");
        setError(result.error);
      }
    } catch (caught) {
      if (runTokenRef.current === runToken && !controller.signal.aborted) {
        setStage("FAILED");
        setError(safeDrawerError(caught));
      }
    } finally {
      manifestText = null;
      manifest = null;
      if (runTokenRef.current === runToken) {
        abortControllerRef.current = null;
        setSubmitting(false);
      }
    }
  };

  return (
    <Drawer
      aria-label="新建自有商品导入"
      destroyOnHidden
      footer={
        <Flex justify="space-between">
          <Button aria-label="取消" onClick={handleClose}>
            取消
          </Button>
          <Button
            aria-label="开始导入"
            disabled={!manifestFile || assetFiles.length === 0}
            loading={submitting}
            onClick={() => void handleSubmit()}
            type="primary"
          >
            开始导入
          </Button>
        </Flex>
      }
      onClose={handleClose}
      open={open}
      title="新建自有商品导入"
      size="large"
    >
      <Space orientation="vertical" size="large" style={{ width: "100%" }}>
        <Alert
          description="这里不是网页采集入口。清单和素材只能来自您有权使用的商品资料，文件中不得包含 Cookie、Token、浏览器会话或其他凭据。"
          showIcon
          title="当前仅支持 1688 清单 v1.1 授权资料与配套素材"
          type="info"
        />
        <MagicCard>
          <Space orientation="vertical" size="small" style={{ width: "100%" }}>
            <Typography.Title level={5}>1. 选择商品清单</Typography.Title>
            <input
              accept=".json,application/json"
              aria-label="选择商品清单 JSON"
              onChange={handleManifest}
              ref={manifestInputRef}
              type="file"
            />
            {manifestFile ? (
              <Typography.Text>{manifestFile.name}</Typography.Text>
            ) : null}
          </Space>
        </MagicCard>

        <MagicCard>
          <Space orientation="vertical" size="small" style={{ width: "100%" }}>
            <Typography.Title level={5}>2. 选择商品素材</Typography.Title>
            <input
              accept="image/jpeg,image/png,image/webp"
              aria-label="选择商品素材文件"
              multiple
              onChange={handleAssets}
              ref={assetInputRef}
              type="file"
            />
            {assetFiles.map((file, index) => (
              <Typography.Text key={`${file.name}-${file.size}-${index}`}>
                {file.name}
              </Typography.Text>
            ))}
          </Space>
        </MagicCard>

        {submitting || stage === "COMPLETED" ? (
          <section aria-live="polite">
            <Typography.Text strong>{STAGE_LABELS[stage]}</Typography.Text>
            <Progress
              percent={STAGE_PROGRESS[stage]}
              status={stage === "COMPLETED" ? "success" : "active"}
            />
          </section>
        ) : null}

        {error ? (
          <Alert
            description={
              error.requestId ? `请求 ID：${error.requestId}` : undefined
            }
            message={error.message}
            role="alert"
            showIcon
            type="error"
          />
        ) : null}
      </Space>
    </Drawer>
  );
}
