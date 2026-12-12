"""Gửi báo cáo Top Bounty hàng ngày qua Telegram Bot (tùy chọn)."""

from __future__ import annotations

import os
from typing import Any

import requests


def send_telegram_report(items: list[dict[str, Any]], top_n: int = 5) -> bool:
    """Gửi tóm tắt Top N bounty tới Telegram nếu đã cấu hình TELEGRAM_BOT_TOKEN & TELEGRAM_CHAT_ID."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()

    if not token or not chat_id or token == "your_telegram_bot_token_here":
        print("   [Telegram] Chưa cấu hình TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID trong .env -> bỏ qua gửi tin.")
        return False

    if not items:
        text = "🎯 Gemini Bounty Hunter: Hôm nay chưa tìm thấy kèo mới phù hợp."
    else:
        lines = [f"🎯 <b>Top {min(len(items), top_n)} Bounty Ngon Nhất Hôm Nay</b>\n"]
        for idx, b in enumerate(items[:top_n], start=1):
            score = b.get("score", "?")
            reward = b.get("reward", "Chưa ghi rõ")
            comp = b.get("competition", "N/A")
            title = (b.get("title") or "").replace("<", "&lt;").replace(">", "&gt;")
            summary = (b.get("summary_vi") or "").replace("<", "&lt;").replace(">", "&gt;")
            url = b.get("url", "")
            lines.append(
                f"<b>{idx}. [{score}/10] {title}</b>\n"
                f"💰 Thưởng: {reward} | Cạnh tranh: {comp}\n"
                f"📝 {summary}\n"
                f"🔗 {url}\n"
            )
        lines.append("👉 Copy 1 link bài tập bạn thích dán vào Antigravity: <i>\"Giải & chạy test thật kèo này giúp mình\"</i>!")
        text = "\n".join(lines)[:4000]

    api_url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        resp = requests.post(
            api_url,
            json={
                "chat_id": chat_id,
                "text": text,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=15,
        )
        resp.raise_for_status()
        print("   [Telegram] Đã gửi báo cáo thành công tới Telegram của bạn!")
        return True
    except Exception as exc:
        print(f"   [Telegram] Lỗi khi gửi thông báo: {exc}")
        return False


def send_telegram_file(file_path: str, caption: str = "") -> bool:
    """Gửi đính kèm file thành phẩm (FINAL_SUBMISSION.md / REVIEW_SUMMARY_VI.md) về Telegram."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id or token == "your_telegram_bot_token_here":
        return False

    api_url = f"https://api.telegram.org/bot{token}/sendDocument"
    try:
        with open(file_path, "rb") as f:
            resp = requests.post(
                api_url,
                data={"chat_id": chat_id, "caption": caption[:1000]},
                files={"document": f},
                timeout=20,
            )
        resp.raise_for_status()
        print(f"   [Telegram] Đã gửi file đính kèm {file_path} về Telegram!")
        return True
    except Exception as exc:
        print(f"   [Telegram] Lỗi khi gửi file: {exc}")
        return False
