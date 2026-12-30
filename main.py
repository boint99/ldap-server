# -*- coding: utf-8 -*-
"""Điểm chạy trực tiếp backend: `python main.py`.

Production (Windows Service / NSSM) nên gọi uvicorn trực tiếp:
    python -m uvicorn src.app:app --host 0.0.0.0 --port 5000
"""
import uvicorn

from src.core.config import AppConfig

if __name__ == "__main__":
    uvicorn.run("src.app:app", host=AppConfig.HOST, port=AppConfig.PORT, reload=False)
