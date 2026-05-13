"""
FastAPI Web 服务 - 统一入口
支持：本地开发、腾讯云函数 Web 模式（``uvicorn main:app``）。
"""

import logging

from config.env import load_env_file
from config.typed_settings import get_settings
from logging_config import setup_logging

load_env_file()

setup_logging(debug=get_settings().debug)
logger = logging.getLogger("main")

from api.application import create_app  # noqa: E402 — 须在 load_env / setup_logging 之后

app = create_app()


if __name__ == "__main__":
    import uvicorn

    logger.info("本地启动: docs=http://localhost:9000/docs health=http://localhost:9000/health")
    uvicorn.run(app, host="0.0.0.0", port=9000)
