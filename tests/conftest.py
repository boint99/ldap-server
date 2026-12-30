# -*- coding: utf-8 -*-
"""Cấu hình chung cho pytest.

- Ép DB vào thư mục tạm (BASE_DIR) → không đụng data/app.db thật.
- Ép SECRET_KEY + ALLOWED_IPS tất định (đặt TRƯỚC khi import config/app).
- Mỗi test chạy trên DB sạch + store OTP/token sạch.
- `client`: TestClient KHÔNG kích hoạt lifespan (tránh warm-cache + scheduler đụng AD).
"""
import os
import pathlib
import sys
import tempfile

# --- Phải set env TRƯỚC khi import bất kỳ module nào của src (đọc lúc import) ---
_TMP = pathlib.Path(tempfile.mkdtemp(prefix="act_test_"))
os.environ["BASE_DIR"] = str(_TMP)                 # DB_PATH → <tmp>/data/app.db
os.environ["SECRET_KEY"] = "test-secret-key-for-pytest-0123456789"
os.environ["ALLOWED_IPS"] = ""                     # mặc định: cho phép mọi IP
# load_dotenv dùng override=False → các giá trị ở trên được giữ nguyên.

_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import pytest  # noqa: E402

from src.core import database as db  # noqa: E402
from src.stores import otp_store, token_store  # noqa: E402

_ALL_TABLES = ("reset_logs", "audit_logs", "settings", "notify_logs",
               "ad_users", "admin_sessions", "user_handles")


@pytest.fixture(autouse=True)
def _fresh_state():
    """DB sạch + store in-memory sạch trước mỗi test."""
    db.init_db()
    with db.get_db() as con:
        for t in _ALL_TABLES:
            con.execute(f"DELETE FROM {t}")
    otp_store._store.clear()
    token_store._store.clear()
    token_store._last_request.clear()
    yield


@pytest.fixture
def client():
    """TestClient không chạy lifespan (dùng trực tiếp, không 'with')."""
    from fastapi.testclient import TestClient

    from src.app import app
    return TestClient(app)


@pytest.fixture
def fake_user():
    """User AD giả lập (enabled, có email)."""
    return {
        "username": "nguyenvana",
        "dn": "CN=Nguyen Van A,OU=HO,DC=actad1,DC=local",
        "display_name": "Nguyen Van A",
        "mail": "nguyenvana@vienthongact.vn",
        "uac": 512,            # NORMAL_ACCOUNT, không disable
        "pwd_last_set": 133000000000000000,
        "department": "IT",
        "title": "Nhan vien",
    }
