import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import App from "./App";

describe("App", () => {
  it("shows the product factory title and import link", () => {
    render(<App />);

    expect(screen.getByRole("heading", { name: "俄罗斯 Ozon 商品内容工厂" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "资料导入" })).toBeTruthy();
  });
});
