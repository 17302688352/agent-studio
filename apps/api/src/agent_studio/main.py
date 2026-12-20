from fastapi import FastAPI

app = FastAPI(
    title="Agent Studio API",
    description="Agent Studio 后端服务",
    version="0.1.0",
)


@app.get("/", tags=["System"], summary="获取服务信息")
async def root() -> dict[str, str]:
    return {"name": app.title, "version": app.version}


@app.get("/health", tags=["System"], summary="服务存活检查")
async def health() -> dict[str, str]:
    return {"status": "ok"}
