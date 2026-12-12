"""Dùng Gemini Flash chấm điểm và tóm tắt bounty bằng tiếng Việt theo hồ sơ cá nhân."""

from __future__ import annotations

import json
import re
from typing import Any

from core.llm_router import LLMRouter


def _safe_parse_json(raw: str) -> dict[str, Any]:
    """Làm sạch markdown fence và dấu phẩy thừa trước khi parse JSON."""
    text = raw.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    # Xóa dấu phẩy thừa trước } hoặc ]
    text = re.sub(r",\s*([}\]])", r"\1", text)
    return json.loads(text)

SYSTEM_PROMPT = """Bạn là chuyên gia săn Bounty (nhiệm vụ treo thưởng) cho người mới bắt đầu.
Nhiệm vụ của bạn là đọc hồ sơ người dùng và danh sách bounty thô, sau đó chấm điểm độ phù hợp.
Nguyên tắc:
- Ưu tiên kèo có thưởng rõ ràng, ít đối thủ cạnh tranh, vừa sức người mới (tài liệu, viết bài, nghiên cứu, thiết kế cơ bản, script nhỏ).
- Cảnh báo nếu dự án có dấu hiệu cấm AI hoặc yêu cầu quá khó.
- Trả về DUY NHẤT JSON hợp lệ theo đúng cấu trúc yêu cầu, viết giải thích bằng tiếng Việt ngắn gọn, dễ hiểu."""


def score_bounties(
    router: LLMRouter,
    bounties: list[dict[str, Any]],
    profile: dict[str, Any],
    experience_context: str = "",
) -> list[dict[str, Any]]:
    """Chấm điểm hàng loạt bounty trong 1 lần gọi để tiết kiệm tối đa quota API."""
    if not bounties:
        return []

    compact_bounties = [
        {
            "id": b["id"],
            "source": b["source"],
            "title": b["title"],
            "sponsor": b["repo_or_sponsor"],
            "reward": b["reward"],
            "competition_count": b["comments_or_submissions"],
            "labels": b["labels"][:6],
            "description": b["description"][:600],
        }
        for b in bounties
    ]

    exp_block = f"\n\n{experience_context}\n" if experience_context else ""
    prompt = f"""Hồ sơ người dùng:
{json.dumps(profile.get("user_profile", {}), ensure_ascii=False, indent=2)}{exp_block}
Danh sách bounty cần chấm điểm:
{json.dumps(compact_bounties, ensure_ascii=False, indent=2)}

Hãy trả về JSON dạng:
{{
  "scored": [
    {{
      "id": "id của bounty",
      "score": 8,
      "competition": "Thấp | Trung bình | Cao",
      "ai_policy_note": "Thân thiện AI / Cần ghi chú dùng AI / Có thể cấm AI",
      "summary_vi": "Tóm tắt đề bài bằng tiếng Việt trong 1-2 câu dễ hiểu",
      "reason_vi": "Lý do chấm điểm này",
      "action_hint_vi": "Gợi ý hướng làm nhanh nếu chọn kèo này"
    }}
  ]
}}"""

    parsed: dict[str, Any] = {}
    for attempt in range(2):
        raw = router.call(role="scorer", prompt=prompt, system_prompt=SYSTEM_PROMPT, json_mode=True)
        try:
            parsed = _safe_parse_json(raw)
            break
        except json.JSONDecodeError:
            if attempt == 0:
                print("   [Scorer] JSON từ model hơi lỗi định dạng -> đang tự thử lại...")
            else:
                print("   [Scorer] Không parse được JSON sau 2 lần -> giữ nguyên danh sách thô.")
                return bounties

    scored_list = parsed.get("scored", [])

    by_id = {b["id"]: b for b in bounties}
    merged: list[dict[str, Any]] = []
    for item in scored_list:
        bid = item.get("id")
        if bid in by_id:
            combined = {**by_id[bid], **item}
            merged.append(combined)

    merged.sort(key=lambda x: float(x.get("score", 0)), reverse=True)
    return merged
