"""FastAPI 入口。"""
import logging

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .database import engine, Base
from .routers import auth, users, courses, missions, sessions
from .routers import settings as settings_router
from . import security  # noqa: F401  触发密钥初始化

logger = logging.getLogger("ys_drone")

# 启动时建表（migrate.py 也会跑，这里兜底）
Base.metadata.create_all(bind=engine)

app = FastAPI(title=settings.APP_NAME, version="1.0.0")

# CORS：未显式配置白名单时不挂载，即仅同源
cors_origins = settings.cors_origin_list
if cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )


# 安全响应头
@app.middleware("http")
async def security_headers(request, call_next):
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    return resp


# 统一异常
@app.exception_handler(HTTPException)
async def http_error(request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code,
                        content={"code": exc.status_code, "msg": str(exc.detail),
                                 "data": None},
                        headers=exc.headers)


@app.exception_handler(Exception)
async def all_error(request, exc):
    logger.exception("未处理异常 %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500,
                        content={"code": 500, "msg": "服务器内部错误", "data": None})


# 路由
app.include_router(auth.router, prefix="/api")
app.include_router(users.router, prefix="/api")
app.include_router(courses.router, prefix="/api")
app.include_router(missions.router, prefix="/api")
app.include_router(sessions.router, prefix="/api")
app.include_router(settings_router.router, prefix="/api")


@app.get("/api/health")
def health():
    return {"code": 0, "msg": "ok",
            "data": {"status": "up", "app": settings.APP_NAME, "version": "1.0.0"}}


# 静态前端（子路径部署友好）
import os
frontend_dir = settings.FRONTEND_DIR
if os.path.isdir(frontend_dir):
    app.mount("/static", StaticFiles(directory=frontend_dir), name="static")

    @app.get("/")
    def root():
        return FileResponse(os.path.join(frontend_dir, "student", "index.html"))

    @app.get("/admin/")
    def admin_root():
        return FileResponse(os.path.join(frontend_dir, "admin", "index.html"))

    @app.get("/{page}.html")
    def student_page(page: str):
        p = os.path.join(frontend_dir, "student", f"{page}.html")
        if os.path.isfile(p):
            return FileResponse(p)
        return JSONResponse(status_code=404, content={"code": 404, "msg": "not found"})

    # 公共资源（HTML 里用 ./common.css / ../common.css 引用，浏览器解析到根路径）
    @app.get("/common.css")
    def _common_css():
        return FileResponse(os.path.join(frontend_dir, "common.css"))

    @app.get("/common.js")
    def _common_js():
        return FileResponse(os.path.join(frontend_dir, "common.js"))
