import { Flex, Typography } from "antd";

import type { MasterProduct } from "./api";

type Props = {
  product: MasterProduct;
  compact?: boolean;
};

export function ProductIdentity({ product, compact = false }: Props) {
  const identity = product.production_summary.identity;
  const imageSize = compact ? 48 : 64;
  return (
    <Flex align="center" gap={12} style={{ minWidth: 0 }}>
      {identity.thumbnail_url ? (
        <img
          src={identity.thumbnail_url}
          alt={`${product.name}主图`}
          width={imageSize}
          height={imageSize}
          loading="lazy"
          style={{
            width: imageSize,
            height: imageSize,
            objectFit: "cover",
            borderRadius: 8,
            border: "1px solid #d9e0e8",
            background: "#f5f7fa",
            flex: "0 0 auto",
          }}
        />
      ) : (
        <div
          aria-label={`${product.name}暂无主图`}
          style={{
            width: imageSize,
            height: imageSize,
            display: "grid",
            placeItems: "center",
            borderRadius: 8,
            border: "1px dashed #b8c2cf",
            color: "#526173",
            background: "linear-gradient(145deg, #f8fafc, #e9eef4)",
            fontSize: 12,
            fontWeight: 600,
            flex: "0 0 auto",
          }}
        >
          暂无主图
        </div>
      )}
      <div style={{ minWidth: 0 }}>
        <Typography.Text strong ellipsis style={{ display: "block", color: "#122033" }}>
          {product.name}
        </Typography.Text>
        {identity.source_title !== product.name ? (
          <Typography.Text type="secondary" ellipsis style={{ display: "block", fontSize: 12 }}>
            {identity.source_title}
          </Typography.Text>
        ) : null}
        <Typography.Text type="secondary" style={{ display: "block", fontSize: 12 }}>
          {product.product_code} · {product.production_summary.metrics.sku_count} SKU · {identity.variant_summary}
        </Typography.Text>
        <Typography.Text type="secondary" style={{ display: "block", fontSize: 12 }}>
          {identity.source_platform ?? "未绑定来源"} · {identity.supplier_name ?? "未设置供应商"}
        </Typography.Text>
      </div>
    </Flex>
  );
}
