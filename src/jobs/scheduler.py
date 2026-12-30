# -*- coding: utf-8 -*-
"""APScheduler chạy nền — gửi email nhắc hết hạn mật khẩu.

Lịch mặc định: 08:00 hàng ngày, nhắc khi còn 14 / 7 / 1 ngày (cấu hình trong settings).
"""
import datetime
import logging

from apscheduler.schedulers.background import BackgroundScheduler

from src.core import database as db
from src.services import ldap_service, mailer

logger = logging.getLogger(__name__)


def notify_expiring_job() -> int:
    """Quét user AD, gửi email nhắc theo các mốc ngày đã cấu hình. Trả về số email đã gửi."""
    if db.get_setting("notify_enabled") != "true":
        logger.info("notify_expiring_job: đang tắt (notify_enabled=false)")
        return 0

    remind_days = {int(d) for d in db.get_setting("notify_days").split(",") if d.strip().isdigit()}
    app_url = db.get_setting("app_url") or "http://localhost"
    max_age = int(db.get_setting("max_pwd_age_days") or 0)
    today = datetime.date.today()
    sent = 0

    for u in db.get_all_cached_users():
        if u["uac"] & ldap_service.UAC_ACCOUNTDISABLE or not u["mail"]:
            continue
        status, expiry = ldap_service.calc_expiry(u["pwd_last_set"], max_age, u["uac"])
        if status != "active" or not expiry:
            continue
        days_left = (expiry - today).days
        if days_left not in remind_days:
            continue
        if db.already_notified_today(u["username"], days_left):
            continue
        ok, _ = mailer.send_expiry_reminder(u["mail"], u["display_name"], expiry, days_left, app_url)
        if ok:
            db.log_notify(u["username"], u["mail"], days_left)
            db.log_event("email.notify_sent", actor="system", target=u["username"],
                         status="success", detail=f"nhắc hết hạn: còn {days_left} ngày")
            sent += 1

    logger.info("notify_expiring_job: đã gửi %d email (ngày %s)", sent, today)
    return sent


def _daily_job() -> None:
    """Sync cache trước rồi mới gửi nhắc (đảm bảo pwdLastSet mới nhất)."""
    count = ldap_service.refresh_cache()
    db.log_event("cache.refresh", actor="scheduler",
                 status="fail" if count < 0 else "success",
                 detail="job hàng ngày: " + ("lỗi kết nối AD" if count < 0 else f"{count} user"))
    sent = notify_expiring_job()
    db.log_event("notify.run", actor="scheduler", status="success",
                 detail=f"job hàng ngày: gửi {sent} email nhắc hạn")


def start_scheduler() -> BackgroundScheduler:
    hour = int(db.get_setting("notify_hour") or 8)
    scheduler = BackgroundScheduler(timezone="Asia/Ho_Chi_Minh")
    scheduler.add_job(_daily_job, trigger="cron", hour=hour, minute=0,
                      id="notify_expiring", replace_existing=True)
    scheduler.start()
    logger.info("APScheduler started — nhắc hết hạn lúc %02d:00 hàng ngày", hour)
    return scheduler
