# -*- coding: utf-8 -*-
"""SQLite helper — dùng sqlite3 built-in, không cần cài thêm package.

Lưu:
  - reset_logs : lịch sử reset mật khẩu (persist qua restart)
  - settings   : cấu hình thông báo email (key/value)
  - notify_logs: log email nhắc hết hạn đã gửi (chống gửi trùng)
"""
import datetime
import os
import pathlib
import sqlite3
import time

# Đường dẫn tuyệt đối → tránh lỗi khi NSSM chạy service từ thư mục khác
_BASE = pathlib.Path(os.getenv("BASE_DIR", pathlib.Path(__file__).parent))
DB_PATH = _BASE / "data" / "app.db"

SETTING_DEFAULTS = {
    "notify_enabled": "true",
    "notify_days":    "14,7,1",   # danh sách ngày nhắc, cách nhau dấu phẩy
    "notify_hour":    "8",
    "app_url":        "http://localhost",
}


def get_db() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")   # an toàn khi nhiều thread (waitress) đọc/ghi
    con.execute("PRAGMA foreign_keys=ON")
    return con


def init_db() -> None:
    """Gọi 1 lần khi app khởi động — tạo bảng nếu chưa có."""
    with get_db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS reset_logs (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            username    TEXT    NOT NULL,
            ip          TEXT,
            status      TEXT    NOT NULL,   -- 'success' | 'fail'
            reason      TEXT,               -- lý do thất bại (nếu có)
            created_at  TEXT    DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime'))
        );

        CREATE INDEX IF NOT EXISTS idx_reset_logs_username ON reset_logs(username);
        CREATE INDEX IF NOT EXISTS idx_reset_logs_created  ON reset_logs(created_at);

        -- Nhật ký kiểm toán TỔNG HỢP: ghi mọi sự kiện để rà soát.
        -- TUYỆT ĐỐI không ghi nội dung mật khẩu — chỉ ai/làm gì/khi nào/kết quả.
        CREATE TABLE IF NOT EXISTS audit_logs (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            event       TEXT    NOT NULL,              -- mã sự kiện, vd: admin.login
            actor       TEXT,                           -- ai thực hiện (username / '-' / 'system')
            target      TEXT,                           -- đối tượng bị tác động (user / khóa cấu hình / path)
            ip          TEXT,
            status      TEXT    NOT NULL DEFAULT 'info',-- success | fail | info | warn
            detail      TEXT,                           -- mô tả thêm (KHÔNG chứa mật khẩu)
            created_at  TEXT    DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime'))
        );

        CREATE INDEX IF NOT EXISTS idx_audit_event   ON audit_logs(event);
        CREATE INDEX IF NOT EXISTS idx_audit_actor   ON audit_logs(actor);
        CREATE INDEX IF NOT EXISTS idx_audit_status  ON audit_logs(status);
        CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs(created_at);

        CREATE TABLE IF NOT EXISTS settings (
            key     TEXT PRIMARY KEY,
            value   TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS notify_logs (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            username    TEXT    NOT NULL,
            email       TEXT,
            days_left   INTEGER,
            sent_at     TEXT    DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime'))
        );

        -- Cache thông tin user AD → tránh query LDAP nhiều lần
        CREATE TABLE IF NOT EXISTS ad_users (
            username      TEXT PRIMARY KEY COLLATE NOCASE,
            dn            TEXT NOT NULL,
            display_name  TEXT,
            mail          TEXT,
            uac           INTEGER DEFAULT 0,
            pwd_last_set  INTEGER DEFAULT 0,
            synced_at     TEXT DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime'))
        );

        CREATE INDEX IF NOT EXISTS idx_ad_users_mail ON ad_users(mail);

        -- Theo dõi phiên admin phía server (để ép 1 phiên/user + hết hạn nhàn rỗi).
        -- KHÔNG lưu mật khẩu/cookie — chỉ 1 session_id ngẫu nhiên + mốc thời gian.
        CREATE TABLE IF NOT EXISTS admin_sessions (
            username    TEXT PRIMARY KEY COLLATE NOCASE,
            session_id  TEXT NOT NULL,
            created_at  REAL NOT NULL,   -- epoch giây
            last_seen   REAL NOT NULL    -- epoch giây (cập nhật mỗi request)
        );
        """)


def log_event(event: str, *, actor: str = "-", status: str = "info",
              ip: str | None = None, target: str | None = None,
              detail: str | None = None) -> None:
    """Ghi 1 sự kiện vào nhật ký kiểm toán tổng hợp (audit_logs).

    TUYỆT ĐỐI không truyền nội dung mật khẩu vào đây. Hàm được bọc try/except để
    việc ghi log KHÔNG BAO GIỜ làm hỏng luồng nghiệp vụ chính.
    """
    try:
        with get_db() as con:
            con.execute(
                "INSERT INTO audit_logs (event, actor, target, ip, status, detail) "
                "VALUES (?,?,?,?,?,?)",
                (event, actor or "-", target, ip, status or "info", detail),
            )
    except Exception:
        import logging
        logging.getLogger(__name__).exception("log_event thất bại: %s", event)


def log_reset(username: str, ip: str, status: str, reason: str | None = None) -> None:
    """Ghi 1 dòng lịch sử reset. KHÔNG bao giờ ghi nội dung mật khẩu.

    Đồng thời nhân bản sang audit_logs để nhật ký tổng hợp là bản ghi ĐẦY ĐỦ.
    """
    with get_db() as con:
        con.execute(
            "INSERT INTO reset_logs (username, ip, status, reason) VALUES (?,?,?,?)",
            (username, ip, status, reason),
        )
    # Mirror vào nhật ký tổng hợp (phân loại đổi MK vs reset theo tiền tố lý do)
    event = "password.change" if (reason or "").startswith("đổi MK") else "password.reset"
    log_event(event, actor=username, target=username, ip=ip, status=status, detail=reason)


# --------------------------------------------------------------------------- #
#  Phiên admin (server-side) — ép 1 phiên/user + hết hạn do nhàn rỗi
# --------------------------------------------------------------------------- #
def get_admin_session(username: str) -> dict | None:
    with get_db() as con:
        row = con.execute(
            "SELECT username, session_id, created_at, last_seen "
            "FROM admin_sessions WHERE username=?", (username,)).fetchone()
    return dict(row) if row else None


def upsert_admin_session(username: str, session_id: str) -> None:
    """Tạo/ghi đè phiên hiện hành của user (dùng khi đăng nhập thành công)."""
    now = time.time()
    with get_db() as con:
        con.execute(
            "INSERT OR REPLACE INTO admin_sessions (username, session_id, created_at, last_seen) "
            "VALUES (?,?,?,?)", (username, session_id, now, now))


def touch_admin_session(username: str, session_id: str) -> bool:
    """Cập nhật last_seen (sliding idle). Trả về False nếu session_id không khớp."""
    with get_db() as con:
        cur = con.execute(
            "UPDATE admin_sessions SET last_seen=? WHERE username=? AND session_id=?",
            (time.time(), username, session_id))
    return cur.rowcount > 0


def delete_admin_session(username: str) -> None:
    with get_db() as con:
        con.execute("DELETE FROM admin_sessions WHERE username=?", (username,))


def get_setting(key: str) -> str:
    with get_db() as con:
        row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else SETTING_DEFAULTS.get(key, "")


def set_setting(key: str, value: str) -> None:
    with get_db() as con:
        con.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?,?)",
            (key, value),
        )


# --------------------------------------------------------------------------- #
#  Chính sách mật khẩu domain (cache lại giá trị AD đang áp dụng)
#  CHỈ lưu các con số chính sách — KHÔNG BAO GIỜ lưu mật khẩu.
# --------------------------------------------------------------------------- #
def save_domain_policy(policy: dict) -> None:
    """Lưu chính sách lấy từ AD vào bảng settings để query lần sau."""
    if not policy:
        return
    set_setting("pol_min_length",        str(policy.get("min_length", 0)))
    set_setting("pol_history",           str(policy.get("history", 0)))
    set_setting("pol_complexity",        "true" if policy.get("complexity") else "false")
    set_setting("pol_min_age_days",      str(policy.get("min_age_days", 0)))
    set_setting("max_pwd_age_days",      str(policy.get("max_age_days", 0)))
    set_setting("pol_lockout_threshold", str(policy.get("lockout_threshold", 0)))
    set_setting("pol_synced_at",
                datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


def _setting_int(key: str) -> int:
    try:
        return int(get_setting(key) or 0)
    except (ValueError, TypeError):
        return 0


def get_domain_policy() -> dict:
    """Đọc chính sách đã cache (không query AD). Giá trị AD đang áp dụng."""
    return {
        "min_length":        _setting_int("pol_min_length"),
        "history":           _setting_int("pol_history"),
        "complexity":        (get_setting("pol_complexity") or "false") == "true",
        "min_age_days":      _setting_int("pol_min_age_days"),
        "max_age_days":      _setting_int("max_pwd_age_days"),
        "lockout_threshold": _setting_int("pol_lockout_threshold"),
        "synced_at":         get_setting("pol_synced_at") or "",
    }


# --------------------------------------------------------------------------- #
#  Cache user AD
# --------------------------------------------------------------------------- #
_USER_COLS = ("username", "dn", "display_name", "mail", "uac", "pwd_last_set")


def _row_to_user(row: sqlite3.Row) -> dict:
    return {
        "username":     row["username"],
        "dn":           row["dn"],
        "display_name": row["display_name"] or row["username"],
        "mail":         row["mail"] or "",
        "uac":          row["uac"] or 0,
        "pwd_last_set": row["pwd_last_set"] or 0,
        "synced_at":    row["synced_at"],
    }


def upsert_user(user: dict) -> None:
    """Thêm/cập nhật 1 user trong cache. `user` là dict từ _find_user."""
    with get_db() as con:
        con.execute(
            """INSERT INTO ad_users (username, dn, display_name, mail, uac, pwd_last_set, synced_at)
               VALUES (?,?,?,?,?,?, strftime('%Y-%m-%d %H:%M:%S','now','localtime'))
               ON CONFLICT(username) DO UPDATE SET
                   dn=excluded.dn, display_name=excluded.display_name, mail=excluded.mail,
                   uac=excluded.uac, pwd_last_set=excluded.pwd_last_set, synced_at=excluded.synced_at""",
            (user["username"], user["dn"], user.get("display_name", ""),
             user.get("mail", ""), user.get("uac", 0), user.get("pwd_last_set", 0)),
        )


def bulk_sync_users(users: list[dict]) -> int:
    """Đồng bộ toàn bộ cache từ AD: xóa user không còn tồn tại, upsert phần còn lại."""
    with get_db() as con:
        con.executemany(
            """INSERT INTO ad_users (username, dn, display_name, mail, uac, pwd_last_set, synced_at)
               VALUES (?,?,?,?,?,?, strftime('%Y-%m-%d %H:%M:%S','now','localtime'))
               ON CONFLICT(username) DO UPDATE SET
                   dn=excluded.dn, display_name=excluded.display_name, mail=excluded.mail,
                   uac=excluded.uac, pwd_last_set=excluded.pwd_last_set, synced_at=excluded.synced_at""",
            [(u["username"], u["dn"], u.get("display_name", ""), u.get("mail", ""),
              u.get("uac", 0), u.get("pwd_last_set", 0)) for u in users],
        )
        # Xóa những user còn trong cache nhưng không còn trong AD
        names = [u["username"] for u in users]
        if names:
            placeholders = ",".join("?" * len(names))
            con.execute(
                f"DELETE FROM ad_users WHERE username NOT IN ({placeholders}) COLLATE NOCASE",
                names,
            )
    return len(users)


def get_cached_user(username: str) -> dict | None:
    with get_db() as con:
        row = con.execute(
            "SELECT * FROM ad_users WHERE username=? COLLATE NOCASE", (username,)
        ).fetchone()
    return _row_to_user(row) if row else None


def get_all_cached_users() -> list[dict]:
    with get_db() as con:
        rows = con.execute("SELECT * FROM ad_users ORDER BY username").fetchall()
    return [_row_to_user(r) for r in rows]


def cache_count() -> int:
    with get_db() as con:
        return con.execute("SELECT COUNT(*) FROM ad_users").fetchone()[0]


# --------------------------------------------------------------------------- #
#  Log email nhắc hết hạn (chống gửi trùng trong ngày)
# --------------------------------------------------------------------------- #
def already_notified_today(username: str, days_left: int) -> bool:
    with get_db() as con:
        row = con.execute(
            """SELECT 1 FROM notify_logs
               WHERE username=? AND days_left=?
                 AND sent_at >= strftime('%Y-%m-%d 00:00:00','now','localtime')
               LIMIT 1""",
            (username, days_left),
        ).fetchone()
    return row is not None


def log_notify(username: str, email: str, days_left: int) -> None:
    with get_db() as con:
        con.execute(
            "INSERT INTO notify_logs (username, email, days_left) VALUES (?,?,?)",
            (username, email, days_left),
        )
