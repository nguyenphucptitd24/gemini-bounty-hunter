"""Model 2 (Editor): Chỉnh sửa, tối ưu code/văn phong tự nhiên và xử lý góp ý từ Giám khảo."""

from __future__ import annotations

from typing import Any

from core.llm_router import LLMRouter

SYSTEM_PROMPT = """You are Model 2 (Editor & Refiner) in a 3-model bounty-solving pipeline.
Your job is to upgrade the draft so it reads and performs like top-1% human work:
1. Eliminate robotic AI clichés ("delve", "in today's fast-paced world", "game-changer", excessive emojis, generic filler).
2. Fix any logical gaps, missing requirements, or code bugs.
3. If Judge feedback is provided, address EVERY issue raised by the Judge thoroughly.
4. Output ONLY the improved, ready-to-submit solution (no meta commentary)."""


def edit_draft(
    router: LLMRouter,
    bounty: dict[str, Any],
    current_draft: str,
    judge_feedback: str = "",
) -> str:
    feedback_block = (
        f"\n\nJudge Feedback to fix:\n{judge_feedback}" if judge_feedback else ""
    )
    prompt = f"""Bounty Title: {bounty.get('title', '')}
Bounty Requirements:
{bounty.get('description', '')}

Current Draft:
{current_draft}{feedback_block}

Produce the upgraded, polished submission now."""
    return router.call(role="editor", prompt=prompt, system_prompt=SYSTEM_PROMPT)
