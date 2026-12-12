"""Quét các issue GitHub công khai có gắn nhãn bounty đang mở."""

from __future__ import annotations

import os
import re
from typing import Any

import requests

REWARD_PATTERN = re.compile(
    r"(\$\s?\d[\d,]*(?:\.\d+)?|\d[\d,]*(?:\.\d+)?\s?(?:USD|USDC|USDT|SOL|ETH))",
    re.IGNORECASE,
)


def _extract_reward(text: str) -> str:
    match = REWARD_PATTERN.search(text or "")
    return match.group(1).strip() if match else "Chưa ghi rõ"


def fetch_repo_bounties(repo_full: str, limit: int = 15, max_comments: int = 25) -> list[dict[str, Any]]:
    """Quét trực tiếp toàn bộ issue đang mở trên 1 repo bounty cụ thể (ví dụ incidere/solana-agent-bounties)."""
    url = f"https://api.github.com/repos/{repo_full}/issues"
    params = {"state": "open", "per_page": min(limit, 30), "sort": "updated", "direction": "desc"}
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "Gemini-Bounty-Hunter/0.1",
    }
    token = (os.getenv("GH_PAT") or os.getenv("GITHUB_TOKEN") or "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        resp = requests.get(url, params=params, headers=headers, timeout=15)
        resp.raise_for_status()
        items = resp.json()
    except Exception as exc:
        print(f"[GitHub Repo Scanner] Lỗi quét {repo_full}: {exc}")
        return []

    owner_low = repo_full.split("/", 1)[0].strip().lower()
    results: list[dict[str, Any]] = []
    for item in items:
        if "pull_request" in item:
            continue
        author_low = ((item.get("user") or {}).get("login") or "").strip().lower()
        if author_low and author_low != owner_low:
            continue
        comments = int(item.get("comments", 0))
        if comments > max_comments:
            continue
        title = (item.get("title") or "").strip()
        body = (item.get("body") or "").strip()
        labels = [lb.get("name", "") for lb in item.get("labels", [])]
        reward_hint = _extract_reward(f"{title} {' '.join(labels)} {body[:400]}")
        results.append(
            {
                "source": "GitHub",
                "id": f"gh-{item.get('id')}",
                "title": title,
                "repo_or_sponsor": repo_full,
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


def fetch_github_bounties(limit: int = 12, max_comments: int = 15) -> list[dict[str, Any]]:
    """Quét đa nguồn trên GitHub: label:bounty, Opire /reward, label:paid/reward có thưởng SOL/USDC/USD."""
    url = "https://api.github.com/search/issues"
    queries = [
        'label:bounty state:open is:issue (SOL OR USDC OR USD) -repo:Ikalus1988/MisakaNet',
        '"/reward" state:open is:issue (USD OR USDC OR "$") -repo:Ikalus1988/MisakaNet',
        'label:paid state:open is:issue (USD OR USDC OR SOL OR "$") -repo:Ikalus1988/MisakaNet',
        'label:reward state:open is:issue (USD OR USDC OR SOL OR "$") -repo:Ikalus1988/MisakaNet',
    ]
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "Gemini-Bounty-Hunter/0.1",
    }
    token = (os.getenv("GH_PAT") or os.getenv("GITHUB_TOKEN") or "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"

    results: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    per_query = max(4, limit // len(queries) + 2)

    for q in queries:
        params = {
            "q": q,
            "sort": "updated",
            "order": "desc",
            "per_page": min(per_query * 2, 15),
        }
        try:
            resp = requests.get(url, params=params, headers=headers, timeout=15)
            resp.raise_for_status()
            items = resp.json().get("items", [])
        except Exception as exc:
            print(f"[GitHub Scanner] Cảnh báo query '{q[:35]}...': {exc}")
            continue

        added_here = 0
        for item in items:
            bid = f"gh-{item.get('id')}"
            if bid in seen_ids:
                continue
            comments = int(item.get("comments", 0))
            if comments > max_comments:
                continue

            title = (item.get("title") or "").strip()
            body = (item.get("body") or "").strip()
            repo_url = item.get("repository_url", "")
            repo_name = "/".join(repo_url.split("/")[-2:]) if repo_url else "unknown"
            labels = [lb.get("name", "") for lb in item.get("labels", [])]
            reward_hint = _extract_reward(f"{title} {' '.join(labels)} {body[:500]}")

            seen_ids.add(bid)
            results.append(
                {
                    "source": "GitHub",
                    "id": bid,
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
            added_here += 1
            if added_here >= per_query or len(results) >= limit:
                break
        if len(results) >= limit:
            break

    return results
