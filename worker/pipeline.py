"""Điều phối Pipeline 3 Model (Tạo -> Sửa -> Duyệt) trong thư mục sandbox cô lập."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from core.llm_router import LLMRouter
from worker.editor import edit_draft
from worker.generator import generate_draft
from worker.judge import judge_submission


def _safe_folder_name(bounty_id: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "_", bounty_id)


def run_three_model_pipeline(
    router: LLMRouter,
    bounty: dict[str, Any],
    sandbox_root: Path,
    max_edit_rounds: int = 2,
) -> Path:
    """Chạy đầy đủ 3 model Tạo -> Sửa -> Duyệt và lưu toàn bộ kết quả vào sandbox."""
    work_dir = sandbox_root / _safe_folder_name(str(bounty.get("id", "bounty")))
    work_dir.mkdir(parents=True, exist_ok=True)

    print(f"\n=== Bắt đầu giải Bounty: {bounty.get('title')} ===")
    print(f"Thư mục cô lập (Sandbox): {work_dir}")

    # Bước 1: Model 1 — Tạo bản nháp
    print("\n[1/3] Model 1 (Generator) đang tạo bản nháp đầu tiên...")
    draft = generate_draft(router, bounty)
    (work_dir / "v1_draft.md").write_text(draft, encoding="utf-8")

    # Bước 2 & 3: Vòng lặp Sửa -> Duyệt (tối đa max_edit_rounds vòng)
    current = draft
    feedback = ""
    last_verdict: dict[str, Any] = {}

    for round_idx in range(1, max_edit_rounds + 1):
        print(f"\n[2/3 - Vòng {round_idx}/{max_edit_rounds}] Model 2 (Editor) đang chỉnh sửa & tối ưu...")
        current = edit_draft(router, bounty, current, judge_feedback=feedback)
        (work_dir / f"v{round_idx + 1}_edited.md").write_text(current, encoding="utf-8")

        print(f"[3/3 - Vòng {round_idx}/{max_edit_rounds}] Model 3 (Judge) đang chấm điểm độc lập...")
        verdict = judge_submission(router, bounty, current)
        last_verdict = verdict
        (work_dir / f"judge_round_{round_idx}.json").write_text(
            json.dumps(verdict, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        score = verdict.get("score", 0)
        passed = bool(verdict.get("passed", False)) or float(score) >= 8
        print(f"   -> Điểm Giám khảo: {score}/10 | Đạt chuẩn: {'CÓ' if passed else 'CHƯA'}")

        if passed:
            break
        feedback = verdict.get("fix_instructions", "")

    # Lưu thành phẩm cuối cùng + Tóm tắt tiếng Việt để bạn duyệt 1 chạm
    final_path = work_dir / "FINAL_SUBMISSION.md"
    final_path.write_text(current, encoding="utf-8")

    strengths = "\n".join(f"- {s}" for s in last_verdict.get("strengths_vi", []))
    issues = "\n".join(f"- {i}" for i in last_verdict.get("issues_vi", []))
    summary_md = f"""# Tóm tắt Duyệt Bài (Chốt chặn 1 chạm)

- **Bounty**: [{bounty.get('title')}]({bounty.get('url')})
- **Nguồn**: {bounty.get('source')} (`{bounty.get('repo_or_sponsor')}`)
- **Phần thưởng**: {bounty.get('reward')}
- **Điểm Giám khảo cuối cùng**: **{last_verdict.get('score', '?')}/10**

## Điểm mạnh
{strengths or "- (Không có)"}

## Điểm cần bạn kiểm tra thêm trước khi nộp
{issues or "- Không phát hiện lỗi nghiêm trọng."}

## File thành phẩm
Mở file `FINAL_SUBMISSION.md` trong cùng thư mục này để xem toàn bộ bài làm, chỉnh sửa nhẹ nếu cần, rồi tự tay nộp lên link bounty ở trên.
"""
    (work_dir / "REVIEW_SUMMARY_VI.md").write_text(summary_md, encoding="utf-8")
    return work_dir
