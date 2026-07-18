from fastapi import FastAPI


app = FastAPI(title="俄罗斯 Ozon 商品内容工厂")


@app.get("/api/v1/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "ozon-content-factory"}
