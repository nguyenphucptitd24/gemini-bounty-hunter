"""Quét các bounty công khai đang mở trên Superteam Earn (Content, Docs, Design, Dev)."""

from __future__ import annotations

from typing import Any

import requests


def fetch_superteam_bounties(limit: int = 10) -> list[dict[str, Any]]:
    """Lấy danh sách bounty đang mở từ API công khai của Superteam Earn."""
    url = "https://earn.superteam.fun/api/listings/"
    params = {
        "take": min(limit, 25),
        "type": "bounty",
        "status": "open",
    }
    headers = {"User-Agent": "Gemini-Bounty-Hunter/0.1"}

    try:
        resp = requests.get(url, params=params, headers=headers, timeout=15)
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        print(f"[Superteam Scanner] Cảnh báo không thể lấy dữ liệu: {exc}")
        return []

    listings = data if isinstance(data, list) else data.get("data", []) or data.get("listings", [])
    results: list[dict[str, Any]] = []

    for item in listings:
        if not isinstance(item, dict):
            continue
        slug = item.get("slug", "")
        title = (item.get("title") or "").strip()
        if not title:
            continue

        reward_amount = item.get("rewardAmount")
        token = item.get("token") or "USDC"
        reward_str = f"{reward_amount} {token}" if reward_amount else "Chưa ghi rõ"

        sponsor = item.get("sponsor") or {}
        sponsor_name = sponsor.get("name", "Superteam Sponsor") if isinstance(sponsor, dict) else str(sponsor)

        skills = item.get("skills") or []
        if isinstance(skills, list):
            skill_names = [
                s.get("skills", str(s)) if isinstance(s, dict) else str(s)
                for s in skills
            ]
        else:
            skill_names = []

        results.append(
            {
                "source": "Superteam Earn",
                "id": f"st-{item.get('id', slug)}",
                "title": title,
                "repo_or_sponsor": sponsor_name,
                "url": f"https://earn.superteam.fun/listings/bounty/{slug}" if slug else "https://earn.superteam.fun",
                "reward": reward_str,
                "comments_or_submissions": item.get("_count", {}).get("Submission", 0)
                if isinstance(item.get("_count"), dict)
                else 0,
                "labels": skill_names,
                "updated_at": item.get("deadline", ""),
                "description": (item.get("description") or "")[:1200],
            }
        )
        if len(results) >= limit:
            break

    return results
