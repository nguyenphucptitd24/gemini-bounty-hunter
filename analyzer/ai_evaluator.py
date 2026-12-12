"""Mô hình AI Đánh giá tự học (Hybrid Statistical + Few-Shot Experience Evaluator).

Tự động học dần từ lịch sử giải bài thật trong `state/eval_history.jsonl` và lưu trọng số
vào `state/evaluator_weights.json` để nâng cao độ chính xác chấm điểm ở các chu kỳ sau.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

REWARD_VALUE_RE = re.compile(
    r"(\$\s?\d[\d,]*(?:\.\d+)?|\d[\d,]*(?:\.\d+)?\s?(?:USD|USDC|USDT|SOL|ETH))",
    re.IGNORECASE,
)
TOKEN_RE = re.compile(r"[a-z0-9]{3,}")
STOP_TOKENS = frozenset(
    {"the", "and", "for", "with", "from", "that", "this", "bounty", "issue", "zero", "gas", "answer", "linked"}
)


def _extract_keywords(text: str) -> set[str]:
    return {w for w in TOKEN_RE.findall((text or "").lower()) if w not in STOP_TOKENS}


def load_eval_history(history_path: Path) -> list[dict[str, Any]]:
    if not history_path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in history_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def train_and_save_weights(
    history_path: Path,
    weights_path: Path,
    allowed_repos: set[str],
) -> dict[str, Any]:
    """Học trọng số repo & từ khóa từ eval_history.jsonl và lưu ra evaluator_weights.json."""
    rows = load_eval_history(history_path)

    repo_stats: dict[str, dict[str, float]] = {}
    keyword_stats: dict[str, dict[str, float]] = {}

    for row in rows:
        repo = (row.get("repo") or "unknown").strip().lower()
        judge_score = float(row.get("judge_score", 0.0))
        submitted = 1.0 if row.get("auto_pr_submitted") else 0.0
        # Reward tín hiệu thành công (0.0 -> 1.0): kết hợp điểm Giám khảo & mở PR thành công
        outcome = min(1.0, (judge_score / 10.0) * 0.65 + submitted * 0.35)

        rs = repo_stats.setdefault(repo, {"count": 0.0, "sum_outcome": 0.0, "sum_judge": 0.0, "prs": 0.0})
        rs["count"] += 1.0
        rs["sum_outcome"] += outcome
        rs["sum_judge"] += judge_score
        rs["prs"] += submitted

        for kw in _extract_keywords(row.get("title", "")):
            ks = keyword_stats.setdefault(kw, {"count": 0.0, "sum_outcome": 0.0})
            ks["count"] += 1.0
            ks["sum_outcome"] += outcome

    # Tính điểm tin cậy Bayesian smoothing (tránh nhiễu khi mới có ít mẫu)
    repo_scores: dict[str, float] = {}
    for repo, st in repo_stats.items():
        prior = 0.75 if repo in allowed_repos else 0.40
        repo_scores[repo] = round((st["sum_outcome"] + prior * 2.0) / (st["count"] + 2.0), 4)

    keyword_scores: dict[str, float] = {}
    for kw, st in keyword_stats.items():
        if st["count"] >= 1:
            keyword_scores[kw] = round((st["sum_outcome"] + 0.5 * 2.0) / (st["count"] + 2.0), 4)

    model_state = {
        "version": 1,
        "samples_trained": len(rows),
        "repo_scores": repo_scores,
        "keyword_scores": keyword_scores,
        "feature_weights": {
            "gemini_radar": 0.40,
            "repo_trust": 0.22,
            "reward_clarity": 0.14,
            "desc_richness": 0.10,
            "low_competition": 0.08,
            "keyword_affinity": 0.06,
        },
    }

    weights_path.parent.mkdir(parents=True, exist_ok=True)
    weights_path.write_text(json.dumps(model_state, ensure_ascii=False, indent=2), encoding="utf-8")
    return model_state


def load_weights(weights_path: Path, history_path: Path, allowed_repos: set[str]) -> dict[str, Any]:
    if weights_path.exists():
        try:
            return json.loads(weights_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return train_and_save_weights(history_path, weights_path, allowed_repos)


def build_experience_context(history_path: Path, max_items: int = 8) -> str:
    """Tạo đoạn tóm tắt kinh nghiệm thực tế để tiêm vào prompt Gemini (Few-Shot Learning)."""
    rows = load_eval_history(history_path)
    if not rows:
        return ""
    recent = rows[-max_items:]
    lines = ["Kinh nghiệm thực tế từ các kèo đã giải gần đây (hãy học theo để chấm điểm sát thực tế hơn):"]
    for r in recent:
        status = "ĐÃ TỰ MỞ PR" if r.get("auto_pr_submitted") else "Chưa mở PR"
        lines.append(
            f"- Repo `{r.get('repo')}` | '{str(r.get('title', ''))[:65]}' | "
            f"Thưởng: {r.get('reward')} | Giám khảo: {r.get('judge_score')}/10 | {status}"
        )
    return "\n".join(lines)


def apply_evaluator_model(
    scored_bounties: list[dict[str, Any]],
    weights: dict[str, Any],
    allowed_repos: set[str],
) -> list[dict[str, Any]]:
    """Kết hợp điểm Gemini Flash + trọng số đã học để ra điểm đánh giá cuối cùng (0-10)."""
    fw = weights.get("feature_weights", {})
    repo_scores = weights.get("repo_scores", {})
    kw_scores = weights.get("keyword_scores", {})

    enriched: list[dict[str, Any]] = []
    for b in scored_bounties:
        gemini_raw = float(b.get("score", 5.0))
        gemini_norm = max(0.0, min(1.0, gemini_raw / 10.0))

        repo = (b.get("repo_or_sponsor") or "").strip().lower()
        is_allowed = repo in allowed_repos
        repo_trust = float(repo_scores.get(repo, 0.85 if is_allowed else 0.42))

        reward_text = f"{b.get('reward', '')} {b.get('title', '')}"
        has_reward = bool(REWARD_VALUE_RE.search(reward_text))
        reward_clarity = 1.0 if has_reward else 0.15

        desc_len = len((b.get("description") or "").strip())
        desc_richness = min(1.0, desc_len / 400.0) if desc_len >= 80 else 0.05

        comp = int(b.get("comments_or_submissions", 0))
        low_competition = 1.0 / (1.0 + math.log1p(max(comp, 0)) / 2.5)

        kws = _extract_keywords(b.get("title", ""))
        matched_kw = [kw_scores[k] for k in kws if k in kw_scores]
        keyword_affinity = sum(matched_kw) / len(matched_kw) if matched_kw else 0.5

        combined_01 = (
            fw.get("gemini_radar", 0.40) * gemini_norm
            + fw.get("repo_trust", 0.22) * repo_trust
            + fw.get("reward_clarity", 0.14) * reward_clarity
            + fw.get("desc_richness", 0.10) * desc_richness
            + fw.get("low_competition", 0.08) * low_competition
            + fw.get("keyword_affinity", 0.06) * keyword_affinity
        )
        final_score = round(min(10.0, max(0.0, combined_01 * 10.0)), 1)

        item = {
            **b,
            "gemini_raw_score": gemini_raw,
            "score": final_score,
            "eval_breakdown": {
                "repo_trust": round(repo_trust, 2),
                "reward_clarity": round(reward_clarity, 2),
                "desc_richness": round(desc_richness, 2),
                "low_competition": round(low_competition, 2),
            },
        }
        enriched.append(item)

    enriched.sort(key=lambda x: float(x.get("score", 0.0)), reverse=True)
    return enriched
