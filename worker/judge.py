"""Model 3 (Judge): Giám khảo độc lập chấm điểm 1-10 và phản biện lỗi chi tiết."""

from __future__ import annotations

import json
from typing import Any

from core.llm_router import LLMRouter

SYSTEM_PROMPT = """You are Model 3 (Strict Independent Judge) in a 3-model bounty-solving pipeline.
Evaluate the submission strictly against the original bounty requirements.
Be critical: detect missing requirements, hallucinations, weak arguments, bugs, or obvious AI-slop tone.
Return ONLY valid JSON matching the requested schema."""


def judge_submission(
    router: LLMRouter,
    bounty: dict[str, Any],
    submission: str,
) -> dict[str, Any]:
    prompt = f"""Original Bounty Title: {bounty.get('title', '')}
Original Requirements:
{bounty.get('description', '')}

Candidate Submission:
{submission}

Return JSON with this exact schema:
{{
  "score": 8,
  "passed": true,
  "strengths_vi": ["Điểm mạnh 1 (tiếng Việt)", "Điểm mạnh 2"],
  "issues_vi": ["Lỗi hoặc điểm yếu cần sửa (tiếng Việt)"],
  "fix_instructions": "Specific actionable instructions in English for the Editor to fix all issues (empty if passed)"
}}
Note: Set "passed": true ONLY if score >= 8."""

    raw = router.call(role="judge", prompt=prompt, system_prompt=SYSTEM_PROMPT, json_mode=True)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {
            "score": 7,
            "passed": False,
            "strengths_vi": [],
            "issues_vi": ["Giám khảo trả về định dạng không chuẩn, cần rà soát thủ công."],
            "fix_instructions": raw[:500],
        }
