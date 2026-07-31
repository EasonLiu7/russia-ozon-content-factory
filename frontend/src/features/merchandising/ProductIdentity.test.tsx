import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import type { MasterProduct } from "./api";
import { ProductIdentity } from "./ProductIdentity";

class ResizeObserverStub implements ResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver = ResizeObserverStub;

const baseProduct = {
  id: "product-1",
  product_code: "GX-001",
  name: "旅行收纳袋",
  brand: "光序",
  default_language: "zh-CN",
  status: "DRAFT",
  row_version: 1,
  variants: [],
  sources: [],
  platform_mappings: [],
  pricing_quotes: [],
  revisions: [],
  readiness: {
    has_primary_source: true,
    mapped_platforms: [],
    listing_ready: false,
  },
  production_summary: {
    identity: {
      thumbnail_url: "https://img.example.test/product.jpg",
      image_state: "AVAILABLE" as const,
      source_title: "1688 加厚旅行收纳袋",
      source_platform: "1688",
      supplier_name: "义乌收纳用品厂",
      variant_summary: "蓝色 / M",
    },
    stage: "MAPPING",
    stage_label: "类目与属性",
    blockers: ["PLATFORM_MAPPING_REQUIRED"],
    next_action: { code: "EDIT_PLATFORM_MAPPING", label: "完善类目与属性" },
    metrics: {
      sku_count: 4,
      source_count: 2,
      backup_source_count: 1,
      attribute_completion: 36,
      latest_margin_rate: null,
    },
    assignee: null,
  },
} satisfies MasterProduct;

it("用主图、标准商品和来源信息建立可辨识商品身份", () => {
  render(<ProductIdentity product={baseProduct} />);

  expect(screen.getByRole("img", { name: "旅行收纳袋主图" })).toHaveAttribute(
    "src",
    "https://img.example.test/product.jpg",
  );
  expect(screen.getByText("旅行收纳袋")).toBeInTheDocument();
  expect(screen.getByText("1688 加厚旅行收纳袋")).toBeInTheDocument();
  expect(screen.getByText("GX-001 · 4 SKU · 蓝色 / M")).toBeInTheDocument();
  expect(screen.getByText("1688 · 义乌收纳用品厂")).toBeInTheDocument();
});

it("没有主图时显示稳定占位而不是空白或重复图标", () => {
  render(
    <ProductIdentity
      product={{
        ...baseProduct,
        production_summary: {
          ...baseProduct.production_summary,
          identity: {
            ...baseProduct.production_summary.identity,
            thumbnail_url: null,
            image_state: "MISSING",
          },
        },
      }}
    />,
  );

  expect(screen.getByLabelText("旅行收纳袋暂无主图")).toBeInTheDocument();
  expect(screen.queryByRole("img")).not.toBeInTheDocument();
});
