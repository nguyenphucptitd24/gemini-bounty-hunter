"""Quét các issue GitHub công khai có gắn nhãn bounty đang mở."""

from __future__ import annotations

import os
import re
from typing import Any

import requests

REWARD_PATTERN = re.compile(r"(\$\s?\d[\d,]*(?:\.\d+)?|\d[\d,]*\s?(?:USD|USDC|USDT))", re.IGNORECASE)


def _extract_reward(text: str) -> str:
    match = REWARD_PATTERN.search(text or "")
    return match.group(1).strip() if match else "Chưa ghi rõ"


def fetch_github_bounties(limit: int = 10, max_comments: int = 15) -> list[dict[str, Any]]:
    """Lấy danh sách issue GitHub có nhãn bounty đang mở (dùng GitHub Search API miễn phí)."""
    url = "https://api.github.com/search/issues"
    params = {
        "q": 'label:bounty state:open is:issue',
        "sort": "updated",
        "order": "desc",
        "per_page": min(limit * 2, 30),
    }
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "Gemini-Bounty-Hunter/0.1",
    }
    token = os.getenv("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        resp = requests.get(url, params=params, headers=headers, timeout=15)
        resp.raise_for_status()
        items = resp.json().get("items", [])
    except Exception as exc:
        print(f"[GitHub Scanner] Cảnh báo không thể lấy dữ liệu: {exc}")
        return []

    results: list[dict[str, Any]] = []
    for item in items:
        comments = int(item.get("comments", 0))
        if comments > max_comments:
            continue

        title = item.get("title", "").strip()
        body = (item.get("body") or "").strip()
        repo_url = item.get("repository_url", "")
        repo_name = "/".join(repo_url.split("/")[-2:]) if repo_url else "unknown"
        labels = [lb.get("name", "") for lb in item.get("labels", [])]
        reward_hint = _extract_reward(f"{title} {' '.join(labels)} {body[:400]}")

        results.append(
            {
                "source": "GitHub",
                "id": f"gh-{item.get('id')}",
                "title": title,
                "repo_or_sponsor": repo_name,
                "url": item.get("html_url", ""),
                "reward": reward_hint,
                "comments_or_submissions": comments,
                "labels": labels,
                "updated_at": item.get("updated_at", ""),
                "description": body,
            }
        )
        if len(results) >= limit:
            break

    return results
