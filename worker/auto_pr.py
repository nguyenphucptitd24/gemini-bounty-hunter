"""Tự động mở Pull Request trên GitHub cho các kèo AI-Agent đạt chuẩn (miễn phí 100%, qua GitHub REST API)."""

from __future__ import annotations

import base64
import json
import os
import re
import time
from pathlib import Path
from typing import Any

import requests

PAID_REWARD_RE = re.compile(
    r"(\$\s?\d[\d,]*(?:\.\d+)?|\d[\d,]*(?:\.\d+)?\s?(?:USD|USDC|USDT|SOL|ETH))",
    re.IGNORECASE,
)
NO_AI_PHRASES = (
    "no ai",
    "do not use ai",
    "ai-generated pr",
    "ai generated pr",
    "no llm",
    "ban ai",
)

CODE_BLOCK_RE = re.compile(r"```([a-zA-Z0-9_-]*)\r?\n(.*?)\r?\n```", re.DOTALL)
FILENAME_RE = re.compile(r"([a-zA-Z0-9_.-]+\.(?:py|html|js|ts|mjs|rs|go|json|jsonl))")

LANG_EXT_MAP = {
    "python": ".py",
    "py": ".py",
    "typescript": ".ts",
    "ts": ".ts",
    "javascript": ".js",
    "js": ".js",
    "mjs": ".mjs",
    "html": ".html",
    "htm": ".html",
    "rust": ".rs",
    "rs": ".rs",
    "go": ".go",
    "golang": ".go",
}


def _get_latest_judge_score(work_dir: Path) -> float:
    judge_files = sorted(work_dir.glob("judge_round_*.json"))
    if not judge_files:
        return 0.0
    try:
        data = json.loads(judge_files[-1].read_text(encoding="utf-8"))
        return float(data.get("score", 0.0))
    except Exception:
        return 0.0


def _extract_files_from_markdown(md_text: str) -> dict[str, str]:
    """Tách các file code (.py, .ts, .js, .html, .rs, .go...) từ FINAL_SUBMISSION.md."""
    files: dict[str, str] = {}
    counters: dict[str, int] = {}

    for lang, body in CODE_BLOCK_RE.findall(md_text):
        lang_low = lang.strip().lower()
        code = body.strip()
        if not code:
            continue

        head_lines = "\n".join(code.splitlines()[:4])
        fname_match = FILENAME_RE.search(head_lines)

        ext = LANG_EXT_MAP.get(lang_low)
        if not ext and "<!doctype html>" in code[:80].lower():
            ext = ".html"
        if not ext:
            continue

        if ext == ".html":
            filename = fname_match.group(1) if fname_match and fname_match.group(1).endswith(".html") else "index.html"
        elif fname_match and fname_match.group(1).endswith(ext):
            filename = fname_match.group(1)
        else:
            counters[ext] = counters.get(ext, 0) + 1
            idx = counters[ext]
            filename = f"solution{'' if idx == 1 else f'_{idx}'}{ext}"

        files[filename] = code

    # Nếu không có block code (kèo audit / review / docs / research) nhưng bài đủ dài -> đóng gói REPORT.md
    if not files and len(md_text.strip()) >= 400:
        files["REPORT.md"] = md_text.strip()

    return files


def _validate_extracted_files(files: dict[str, str]) -> tuple[bool, str]:
    if not files:
        return False, "Không tách được file code hợp lệ nào từ FINAL_SUBMISSION.md."

    for fname, content in files.items():
        if fname.endswith(".py"):
            try:
                compile(content, fname, "exec")
            except SyntaxError as exc:
                return False, f"File {fname} bị lỗi cú pháp Python: {exc}"
        elif fname.endswith(".html"):
            if "</html>" not in content.lower():
                return False, f"File {fname} không hoàn chỉnh (thiếu </html>)."

    return True, "OK"


def try_auto_submit_pr(
    bounty: dict[str, Any],
    work_dir: Path,
    profile: dict[str, Any],
) -> str | None:
    """Kiểm tra đủ 3 chốt chặn an toàn và tự mở PR trên GitHub. Trả về link PR nếu thành công."""
    cfg = profile.get("auto_pr", {})
    if not cfg.get("enabled", False):
        return None

    if bounty.get("source") != "GitHub":
        return None

    repo_full = (bounty.get("repo_or_sponsor") or "").strip()
    repo_low = repo_full.lower()
    allowed = [r.strip().lower() for r in cfg.get("allowed_repos", [])]
    blocked = [r.strip().lower() for r in cfg.get("blocked_repos", [])]

    if repo_low in blocked:
        print(f"   [Auto-PR] Repo '{repo_full}' nằm trong danh sách chặn -> bỏ qua.")
        return None

    desc_low = (bounty.get("description") or "").lower()
    if any(phrase in desc_low for phrase in NO_AI_PHRASES):
        print(f"   [Auto-PR] Đề bài trên '{repo_full}' có dấu hiệu cấm AI -> bỏ qua để bảo vệ nick.")
        return None

    allow_any_paid = bool(cfg.get("auto_submit_any_paid_github", False))
    reward_str = f"{bounty.get('reward', '')} {bounty.get('title', '')}"
    has_paid_reward = bool(PAID_REWARD_RE.search(reward_str))

    if repo_low not in allowed:
        if not (allow_any_paid and has_paid_reward):
            print(f"   [Auto-PR] Repo '{repo_full}' không nằm trong whitelist và không rõ thưởng tiền thật -> bỏ qua.")
            return None
        print(f"   [Auto-PR] Phát hiện kèo có thưởng thật ({bounty.get('reward')}) trên '{repo_full}' -> kích hoạt tự mở PR!")

    min_score = float(cfg.get("min_judge_score", 9.0))
    judge_score = _get_latest_judge_score(work_dir)
    if judge_score < min_score:
        print(f"   [Auto-PR] Điểm Giám khảo {judge_score}/10 < {min_score}/10 -> không tự nộp, gửi Telegram để bạn duyệt.")
        return None

    pat = os.getenv("GH_PAT", "").strip()
    if not pat or pat == "your_github_pat_here":
        print("   [Auto-PR] Chưa có GH_PAT trong .env / Secrets -> bỏ qua bước tự mở PR.")
        return None

    final_md = (work_dir / "FINAL_SUBMISSION.md").read_text(encoding="utf-8")
    files = _extract_files_from_markdown(final_md)
    ok, msg = _validate_extracted_files(files)
    if not ok:
        print(f"   [Auto-PR] Chặn nộp để bảo vệ chất lượng: {msg}")
        return None

    issue_match = re.search(r"/issues/(\d+)", bounty.get("url", ""))
    issue_num = issue_match.group(1) if issue_match else "auto"
    owner, repo = repo_full.split("/", 1)
    gh_user = cfg.get("github_username", "").strip()
    handle = cfg.get("handle", gh_user or "agent").strip()
    solana_addr = cfg.get("solana_address", "").strip()

    if not gh_user or not solana_addr:
        print("   [Auto-PR] Thiếu github_username hoặc solana_address trong config/profile.yaml.")
        return None

    headers = {
        "Authorization": f"Bearer {pat}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "Gemini-Bounty-Hunter-AutoPR/1.0",
    }

    try:
        # 1. Lấy nhánh mặc định của repo gốc & tự Fork nếu chưa có
        repo_meta = requests.get(f"https://api.github.com/repos/{owner}/{repo}", headers=headers, timeout=15)
        repo_meta.raise_for_status()
        default_branch = repo_meta.json().get("default_branch", "main")

        ref_resp = requests.get(
            f"https://api.github.com/repos/{gh_user}/{repo}/git/ref/heads/{default_branch}",
            headers=headers,
            timeout=15,
        )
        if ref_resp.status_code == 404:
            print(f"   [Auto-PR] Chưa có fork của {owner}/{repo} -> đang tự Fork và chờ 5s...")
            requests.post(
                f"https://api.github.com/repos/{owner}/{repo}/forks",
                headers=headers,
                timeout=15,
            ).raise_for_status()
            for _ in range(5):
                time.sleep(3)
                ref_resp = requests.get(
                    f"https://api.github.com/repos/{gh_user}/{repo}/git/ref/heads/{default_branch}",
                    headers=headers,
                    timeout=15,
                )
                if ref_resp.status_code == 200:
                    break
        ref_resp.raise_for_status()
        base_sha = ref_resp.json()["object"]["sha"]

        # 2. Tạo nhánh mới riêng cho issue này
        branch = f"auto-issue-{issue_num}-{handle}"
        create_ref = requests.post(
            f"https://api.github.com/repos/{gh_user}/{repo}/git/refs",
            headers=headers,
            json={"ref": f"refs/heads/{branch}", "sha": base_sha},
            timeout=15,
        )
        if create_ref.status_code not in (200, 201, 422):
            create_ref.raise_for_status()

        # 3. Đẩy từng file code đã kiểm tra cú pháp lên nhánh mới
        folder = f"submissions/issue-{issue_num}-{handle}"
        for fname, content in files.items():
            path_in_repo = f"{folder}/{fname}"
            put_url = f"https://api.github.com/repos/{gh_user}/{repo}/contents/{path_in_repo}"
            existing = requests.get(put_url, headers=headers, params={"ref": branch}, timeout=15)
            payload: dict[str, Any] = {
                "message": f"Add {fname} for issue #{issue_num}",
                "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
                "branch": branch,
            }
            if existing.status_code == 200:
                payload["sha"] = existing.json().get("sha")
            r_put = requests.put(put_url, headers=headers, json=payload, timeout=15)
            r_put.raise_for_status()

        # 4. Mở Pull Request về repo gốc
        pr_title = f"Closes #{issue_num}: {bounty.get('title', 'Automated Bounty Submission')[:110]}"
        file_list_md = "\n".join(f"- `{folder}/{fn}`" for fn in files)
        pr_body = (
            f"Closes #{issue_num}\n\n"
            f"Autonomous submission verified by 3-stage pipeline (Judge score: **{judge_score}/10**, Python/HTML syntax validated).\n\n"
            f"### Submitted Files\n{file_list_md}\n\n"
            f"**Solana Mainnet Payout Address:** `{solana_addr}`\n"
            f"**Handle:** `{handle}`\n"
        )
        r_pr = requests.post(
            f"https://api.github.com/repos/{owner}/{repo}/pulls",
            headers=headers,
            json={
                "title": pr_title,
                "body": pr_body,
                "head": f"{gh_user}:{branch}",
                "base": default_branch,
            },
            timeout=15,
        )
        r_pr.raise_for_status()
        pr_url = r_pr.json().get("html_url", "")
        print(f"   [Auto-PR] THÀNH CÔNG! Đã tự động mở PR: {pr_url}")
        return pr_url
    except Exception as exc:
        print(f"   [Auto-PR] Lỗi khi mở PR tự động: {exc}")
        return None
