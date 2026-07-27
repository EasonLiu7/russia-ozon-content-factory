export const productionQueryKeys = {
  all: ["production"] as const,
  productSkus: (productId: string) =>
    [...productionQueryKeys.all, "product-skus", productId] as const,
};
