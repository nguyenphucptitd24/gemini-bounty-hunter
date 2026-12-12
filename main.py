"""Điểm chạy chính của Gemini Bounty Hunter (Giai đoạn 1 Radar + Giai đoạn 2 3-Model + Giai đoạn 3 Tự động & Dọn rác)."""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

from analyzer.ai_evaluator import (
    apply_evaluator_model,
    build_experience_context,
    load_weights,
    train_and_save_weights,
)
from analyzer.gemini_scorer import score_bounties
from core.llm_router import LLMRouter
from core.notifier import send_telegram_file, send_telegram_report
from scanners.github_scanner import fetch_github_bounties, fetch_repo_bounties
from scanners.superteam_scanner import fetch_superteam_bounties
from worker.auto_pr import try_auto_submit_pr
from worker.pipeline import run_three_model_pipeline

ROOT = Path(__file__).resolve().parent
LAST_SCAN_FILE = ROOT / "outputs" / "last_scan.json"
SANDBOX_DIR = ROOT / "sandbox"
SOLVED_IDS_FILE = ROOT / "state" / "solved_ids.json"
LAST_NOTIFIED_FILE = ROOT / "state" / "last_top_ids.json"
EVAL_HISTORY_FILE = ROOT / "state" / "eval_history.jsonl"
EVALUATOR_WEIGHTS_FILE = ROOT / "state" / "evaluator_weights.json"
RETRY_COUNTS_FILE = ROOT / "state" / "retry_counts.json"


def load_retry_counts() -> dict[str, int]:
    if not RETRY_COUNTS_FILE.exists():
        return {}
    try:
        return json.loads(RETRY_COUNTS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_retry_counts(counts: dict[str, int]) -> None:
    RETRY_COUNTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    RETRY_COUNTS_FILE.write_text(json.dumps(counts, ensure_ascii=False, indent=2), encoding="utf-8")


def append_eval_history(entry: dict[str, Any]) -> None:
    EVAL_HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    with EVAL_HISTORY_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def load_json_set(path: Path) -> set[str]:
    if not path.exists():
        return set()
    try:
        return set(json.loads(path.read_text(encoding="utf-8")))
    except Exception:
        return set()


def save_json_set(path: Path, data: set[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(sorted(data), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_solved_ids() -> set[str]:
    return load_json_set(SOLVED_IDS_FILE)


def save_solved_ids(solved_ids: set[str]) -> None:
    save_json_set(SOLVED_IDS_FILE, solved_ids)


def load_profile() -> dict[str, Any]:
    with (ROOT / "config" / "profile.yaml").open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def save_last_scan(items: list[dict[str, Any]]) -> None:
    LAST_SCAN_FILE.parent.mkdir(parents=True, exist_ok=True)
    LAST_SCAN_FILE.write_text(
        json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def prune_sandbox(keep_latest: int = 5) -> int:
    """Xóa các thư mục bounty cũ trong sandbox/, chỉ giữ lại `keep_latest` thư mục mới nhất."""
    if not SANDBOX_DIR.exists():
        return 0
    folders = [p for p in SANDBOX_DIR.iterdir() if p.is_dir()]
    folders.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    to_remove = folders[keep_latest:] if keep_latest > 0 else folders
    for folder in to_remove:
        shutil.rmtree(folder, ignore_errors=True)
    return len(to_remove)


def write_report(items: list[dict[str, Any]], ai_scored: bool, top_n: int) -> Path:
    out_dir = ROOT / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    report_path = out_dir / "daily_report.md"

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        f"# Báo cáo Bounty Hàng ngày ({now_str})",
        "",
        f"- **Chế độ**: {'Đã chấm điểm bằng Gemini Flash' if ai_scored else 'Quét thô (--no-ai)'}",
        f"- **Tổng số kèo hiển thị**: {min(len(items), top_n)} / {len(items)}",
        "- **Giải tự động bằng 3 Model**: Chạy `python main.py --solve <số_thứ_tự>` (ví dụ: `python main.py --solve 1`)",
        "- **Dọn sạch sandbox**: Chạy `python main.py --clean` (hoặc `--clean --keep 2`)",
        "",
        "---",
        "",
    ]

    if not items:
        lines.append("Không tìm thấy bounty nào phù hợp trong lần quét này.")
    else:
        for idx, b in enumerate(items[:top_n], start=1):
            score_str = f" — **Điểm: {b.get('score', '?')}/10**" if ai_scored else ""
            lines.append(f"## {idx}. [{b['title']}]({b['url']}){score_str}")
            lines.append(f"- **Nguồn**: {b['source']} (`{b['repo_or_sponsor']}`)")
            lines.append(f"- **Phần thưởng**: {b['reward']}")
            lines.append(f"- **Lượt tương tác/nộp**: {b['comments_or_submissions']}")
            if ai_scored:
                lines.append(
                    f"- **Cạnh tranh**: {b.get('competition', 'N/A')} | **Chính sách AI**: {b.get('ai_policy_note', 'N/A')}"
                )
                lines.append(f"- **Tóm tắt**: {b.get('summary_vi', '')}")
                lines.append(f"- **Lý do**: {b.get('reason_vi', '')}")
                lines.append(f"- **Gợi ý cách làm**: {b.get('action_hint_vi', '')}")
            lines.append("")

    report_path.write_text("\n".join(lines), encoding="utf-8")
    return report_path


def main() -> None:
    load_dotenv(ROOT / ".env")

    parser = argparse.ArgumentParser(description="Gemini Bounty Hunter (Radar + 3-Model + Auto Daily)")
    parser.add_argument(
        "--no-ai",
        action="store_true",
        help="Chỉ quét danh sách bounty thô mà chưa gọi Gemini chấm điểm.",
    )
    parser.add_argument(
        "--solve",
        type=int,
        default=0,
        help="Số thứ tự kèo trong daily_report.md muốn giải bằng Pipeline 3 Model (ví dụ: --solve 1).",
    )
    parser.add_argument(
        "--solve-all",
        action="store_true",
        help="Tự động giải lần lượt tất cả các kèo đạt điểm >= --min-score trong lần quét gần nhất.",
    )
    parser.add_argument(
        "--min-score",
        type=float,
        default=7.0,
        help="Điểm tối thiểu để --solve-all / --overnight giải (mặc định 7.0).",
    )
    parser.add_argument(
        "--radar-only",
        action="store_true",
        help="Chế độ Radar lấy bài tập hàng ngày: chỉ quét, lọc kèo mới chưa làm, chấm điểm và gửi Top 5 về Telegram (không tự giải/không tự mở PR).",
    )
    parser.add_argument(
        "--overnight",
        action="store_true",
        help="Chế độ chạy ban đêm tiết kiệm token: Quét -> Chấm điểm -> Tự giải tối đa --max-solve kèo ngon nhất -> Gửi file về Telegram.",
    )
    parser.add_argument(
        "--max-solve",
        type=int,
        default=1,
        help="Số kèo tối đa tự giải trong chế độ --overnight để tiết kiệm token (mặc định 1).",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Dọn dẹp các thư mục sản phẩm cũ trong sandbox/ để tránh chật máy.",
    )
    parser.add_argument(
        "--train-eval",
        action="store_true",
        help="Huấn luyện / cập nhật trọng số mô hình AI Evaluator từ state/eval_history.jsonl.",
    )
    parser.add_argument(
        "--keep",
        type=int,
        default=0,
        help="Số thư mục mới nhất giữ lại khi chạy --clean (mặc định 0 = dọn sạch).",
    )
    args = parser.parse_args()

    # Chế độ dọn rác sandbox
    if args.clean:
        removed = prune_sandbox(keep_latest=max(args.keep, 0))
        print(f"Đã dọn sạch {removed} thư mục cũ trong sandbox/ (giữ lại {max(args.keep, 0)} thư mục mới nhất).")
        return

    profile = load_profile()
    allowed_repos = {r.strip().lower() for r in profile.get("auto_pr", {}).get("allowed_repos", [])}

    # Chế độ huấn luyện / xem mô hình AI Evaluator
    if args.train_eval:
        model_state = train_and_save_weights(EVAL_HISTORY_FILE, EVALUATOR_WEIGHTS_FILE, allowed_repos)
        print(f"Đã huấn luyện AI Evaluator từ {model_state['samples_trained']} mẫu thực tế -> {EVALUATOR_WEIGHTS_FILE}")
        print("Điểm tin cậy theo repo:", json.dumps(model_state["repo_scores"], ensure_ascii=False, indent=2))
        return

    router = LLMRouter(ROOT)

    # Chế độ Giai đoạn 2: Giải kèo đã chọn bằng 3 Model (Tạo -> Sửa -> Duyệt)
    if args.solve > 0:
        if not LAST_SCAN_FILE.exists():
            print("Chưa có dữ liệu quét gần nhất. Hãy chạy `python main.py` trước rồi mới dùng `--solve`.")
            return
        items = json.loads(LAST_SCAN_FILE.read_text(encoding="utf-8"))
        idx = args.solve - 1
        if idx < 0 or idx >= len(items):
            print(f"Số thứ tự không hợp lệ. Vui lòng chọn từ 1 đến {len(items)}.")
            return

        max_rounds = int(profile.get("guardrails", {}).get("max_edit_rounds", 2))
        work_dir = run_three_model_pipeline(
            router=router,
            bounty=items[idx],
            sandbox_root=SANDBOX_DIR,
            max_edit_rounds=max_rounds,
        )
        # Tự động giữ tối đa 5 thư mục mới nhất trong sandbox để không bao giờ chật máy
        auto_removed = prune_sandbox(keep_latest=5)
        if auto_removed:
            print(f"   [Auto-Clean] Đã tự động xóa {auto_removed} thư mục sandbox cũ (chỉ giữ 5 kèo gần nhất).")
        print(f"\nHoàn tất 3 Model! Mở xem tóm tắt duyệt bài tại: {work_dir / 'REVIEW_SUMMARY_VI.md'}")
        print(f"Thành phẩm cuối cùng nằm tại: {work_dir / 'FINAL_SUBMISSION.md'}")
        return

    # Chế độ giải hàng loạt tất cả kèo đạt điểm >= --min-score
    if args.solve_all:
        if not LAST_SCAN_FILE.exists():
            print("Chưa có dữ liệu quét gần nhất. Hãy chạy `python main.py` trước rồi mới dùng `--solve-all`.")
            return
        items = json.loads(LAST_SCAN_FILE.read_text(encoding="utf-8"))
        top_n = int(profile.get("filters", {}).get("top_n_report", 5))
        candidates = [
            b for b in items[:top_n]
            if float(b.get("score", 10)) >= args.min_score
        ]
        if not candidates:
            print(f"Không có kèo nào đạt điểm >= {args.min_score}/10 trong Top {top_n}.")
            return

        max_rounds = int(profile.get("guardrails", {}).get("max_edit_rounds", 2))
        print(f"Bắt đầu tự động giải {len(candidates)} kèo (điểm >= {args.min_score}/10)...")
        solved_dirs: list[Path] = []
        for idx, bounty in enumerate(candidates, start=1):
            print(f"\n--- [{idx}/{len(candidates)}] ---")
            try:
                work_dir = run_three_model_pipeline(
                    router=router,
                    bounty=bounty,
                    sandbox_root=SANDBOX_DIR,
                    max_edit_rounds=max_rounds,
                )
                solved_dirs.append(work_dir)
            except Exception as exc:
                print(f"   [Lỗi] Bỏ qua kèo '{bounty.get('title')}': {exc}")

        prune_sandbox(keep_latest=max(5, len(solved_dirs)))
        print(f"\nHoàn tất giải hàng loạt {len(solved_dirs)}/{len(candidates)} kèo! Xem kết quả trong thư mục sandbox/.")
        return

    # Chế độ Giai đoạn 1 + 3: Quét, Chấm điểm & Gửi thông báo Telegram
    filters = profile.get("filters", {})
    max_comments = int(filters.get("max_existing_comments", 15))
    max_to_score = int(filters.get("max_bounties_to_score", 15))
    top_n = int(filters.get("top_n_report", 5))

    print("1. Đang quét bounty từ các repo mục tiêu, GitHub & Superteam Earn...")
    repo_bounties: list[dict[str, Any]] = []
    for repo_full in profile.get("auto_pr", {}).get("allowed_repos", []):
        repo_bounties.extend(fetch_repo_bounties(repo_full, limit=12, max_comments=25))

    gh_bounties = fetch_github_bounties(limit=max_to_score // 2 + 2, max_comments=max_comments)
    st_bounties = fetch_superteam_bounties(limit=max_to_score // 2 + 2)

    # Gộp & khử trùng theo id (ưu tiên repo mục tiêu auto_pr lên đầu để không bỏ sót kèo SOL)
    seen_ids: set[str] = set()
    all_bounties: list[dict[str, Any]] = []
    for b in repo_bounties + st_bounties + gh_bounties:
        bid = str(b.get("id", ""))
        if bid and bid not in seen_ids:
            seen_ids.add(bid)
            all_bounties.append(b)
    all_bounties = all_bounties[:max_to_score]
    print(f"   -> Tìm thấy {len(repo_bounties)} kèo repo mục tiêu, {len(st_bounties)} Superteam Earn và {len(gh_bounties)} GitHub.")

    if args.no_ai:
        save_last_scan(all_bounties)
        report_path = write_report(all_bounties, ai_scored=False, top_n=top_n)
        print(f"2. Đã xuất báo cáo thô tại: {report_path}")
        return

    print("2. Đang chấm điểm bằng Gemini Flash + Mô hình AI Evaluator tự học...")
    exp_context = build_experience_context(EVAL_HISTORY_FILE)
    raw_scored = score_bounties(router, all_bounties, profile, experience_context=exp_context)
    weights = load_weights(EVALUATOR_WEIGHTS_FILE, EVAL_HISTORY_FILE, allowed_repos)
    scored = apply_evaluator_model(raw_scored, weights, allowed_repos)
    save_last_scan(scored)
    report_path = write_report(scored, ai_scored=True, top_n=top_n)
    print(f"3. Hoàn tất! Xem Top {top_n} kèo ngon nhất tại: {report_path}")

    # Chế độ Radar lấy bài tập hàng ngày (--radar-only): chỉ lọc kèo mới chưa làm & gửi Telegram khi có thay đổi
    if args.radar_only:
        solved_ids = load_solved_ids()
        blocked = {r.strip().lower() for r in profile.get("auto_pr", {}).get("blocked_repos", [])}
        fresh = [
            b for b in scored
            if str(b.get("id", "")) not in solved_ids
            and (b.get("repo_or_sponsor") or "").strip().lower() not in blocked
        ]
        top_ids = {str(b.get("id", "")) for b in fresh[:top_n]}
        prev_top_ids = load_json_set(LAST_NOTIFIED_FILE)
        if fresh and top_ids != prev_top_ids:
            send_telegram_report(fresh, top_n=top_n)
            save_json_set(LAST_NOTIFIED_FILE, top_ids)
        else:
            print("   [Radar] Chưa có bài tập mới nào khác lần trước -> không spam Telegram.")
        return

    # Chế độ 24/7 (--overnight): chỉ báo Telegram khi có kèo mới & chỉ giải tối đa max_solve kèo MỚI
    if args.overnight:
        top_ids = {str(b.get("id", "")) for b in scored[:top_n]}
        prev_top_ids = load_json_set(LAST_NOTIFIED_FILE)
        if top_ids != prev_top_ids:
            send_telegram_report(scored, top_n=top_n)
            save_json_set(LAST_NOTIFIED_FILE, top_ids)
        else:
            print("   [24/7] Top 5 không đổi so với lần trước -> không spam Telegram.")

        solved_ids = load_solved_ids()
        allowed_repos = {r.strip().lower() for r in profile.get("auto_pr", {}).get("allowed_repos", [])}
        raw_candidates = [
            b for b in scored
            if float(b.get("score", 0)) >= args.min_score
            and b.get("id") not in solved_ids
            and len((b.get("description") or "").strip()) >= 80
        ]
        # Ưu tiên giải & tự mở PR các kèo thuộc repo uy tín (allowed_repos) trước
        raw_candidates.sort(
            key=lambda b: (
                (b.get("repo_or_sponsor") or "").strip().lower() in allowed_repos,
                float(b.get("score", 0)),
            ),
            reverse=True,
        )
        candidates = raw_candidates[: max(args.max_solve, 1)]
        if not candidates:
            print(f"   [Overnight] Không có kèo MỚI nào đủ đề bài & điểm >= {args.min_score}/10 -> dừng sớm để tiết kiệm token.")
            return
        print(f"\n4. [Overnight] Tự động giải {len(candidates)} kèo MỚI ngon nhất (1 vòng sửa để tiết kiệm token)...")
        for bounty in candidates:
            try:
                work_dir = run_three_model_pipeline(
                    router=router,
                    bounty=bounty,
                    sandbox_root=SANDBOX_DIR,
                    max_edit_rounds=1,
                )
                # Thử tự động mở PR trước, sau đó mới quyết định khóa ID hay cho tự thử lại
                pr_url = try_auto_submit_pr(bounty, work_dir, profile)
                bid = str(bounty.get("id", ""))
                retries = load_retry_counts()
                if pr_url or bounty.get("source") != "GitHub":
                    solved_ids.add(bid)
                    save_solved_ids(solved_ids)
                else:
                    # Nếu kèo GitHub chưa mở được PR -> tự cho phép thử lại tối đa 2 lần rồi mới khóa
                    retries[bid] = int(retries.get(bid, 0)) + 1
                    save_retry_counts(retries)
                    if retries[bid] >= 2:
                        solved_ids.add(bid)
                        save_solved_ids(solved_ids)
                    else:
                        print(f"   [Auto-Retry] Chưa mở được PR lần 1 -> tự động giữ lại để thử lại ở chu kỳ sau!")

                # Ghi lịch sử kết quả để làm dữ liệu cho AI Evaluator ở bước tiếp theo
                judge_files = sorted(work_dir.glob("judge_round_*.json"))
                judge_score = 0.0
                if judge_files:
                    try:
                        judge_score = float(json.loads(judge_files[-1].read_text(encoding="utf-8")).get("score", 0.0))
                    except Exception:
                        pass
                append_eval_history(
                    {
                        "timestamp": datetime.now().isoformat(timespec="seconds"),
                        "id": bounty.get("id"),
                        "title": bounty.get("title"),
                        "repo": bounty.get("repo_or_sponsor"),
                        "reward": bounty.get("reward"),
                        "radar_score": bounty.get("score"),
                        "judge_score": judge_score,
                        "auto_pr_submitted": bool(pr_url),
                        "pr_url": pr_url or "",
                    }
                )
                # Tự học: cập nhật lại trọng số AI Evaluator ngay sau mỗi kèo vừa giải
                train_and_save_weights(EVAL_HISTORY_FILE, EVALUATOR_WEIGHTS_FILE, allowed_repos)
                if pr_url:
                    caption = (
                        f"🚀 ĐÃ TỰ GIẢI, TỰ DUYỆT & TỰ NỘP PR THÀNH CÔNG!\n"
                        f"📌 {bounty.get('title')}\n"
                        f"🔗 Link PR của bạn: {pr_url}\n"
                        f"💰 Ví nhận thưởng: {profile.get('auto_pr', {}).get('solana_address', '')}"
                    )
                else:
                    caption = (
                        f"🌙 Đã tự giải xong!\n"
                        f"📌 {bounty.get('title')}\n"
                        f"💰 {bounty.get('reward')}\n"
                        f"🔗 {bounty.get('url')}\n"
                        f"👉 Xem file đính kèm, kiểm tra 30 giây rồi nộp!"
                    )
                send_telegram_file(str(work_dir / "FINAL_SUBMISSION.md"), caption=caption)
                send_telegram_file(str(work_dir / "REVIEW_SUMMARY_VI.md"), caption="📋 Tóm tắt điểm Giám khảo (tiếng Việt)")
            except Exception as exc:
                print(f"   [Overnight] Lỗi khi giải '{bounty.get('title')}': {exc}")
        prune_sandbox(keep_latest=5)
        return

    send_telegram_report(scored, top_n=top_n)
    print("   -> Để giải tự động kèo số 1 bằng 3 Model, chạy: python main.py --solve 1")


if __name__ == "__main__":
    main()
