import { Button, Result } from "antd";
import { useNavigate } from "react-router-dom";

export function NotFoundPage() {
  const navigate = useNavigate();

  return (
    <main>
      <Result
        status="404"
        title={<h1>页面未找到</h1>}
        subTitle="请检查地址，或返回自有商品导入页面。"
        extra={
          <Button type="primary" onClick={() => navigate("/workspace/imports")}>
            返回自有商品导入
          </Button>
        }
      />
    </main>
  );
}
