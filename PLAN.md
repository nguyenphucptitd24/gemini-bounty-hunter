# Kế hoạch Triển khai: Hệ thống Gemini Bounty Hunter (Đa Model: Tạo → Sửa → Duyệt)

> **Lưu ý:** Kế hoạch này sử dụng kiến trúc **3 Model Đa Hãng (Cross-Model Verification)** giúp tối đa hóa độ chính xác và chống "AI slop", nhưng vẫn tối ưu chi phí cho **người mới bắt đầu** bằng cách dùng **Gemini miễn phí** cho khâu quét hàng ngày và chỉ gọi **OpenRouter (Claude + GPT/DeepSeek)** khi thực sự giải kèo ngon.

---

## 1. Tổng quan Kiến trúc Hệ thống (Multi-Model Pipeline)

Hệ thống hoạt động theo mô hình **Bounded Autonomy (Tự động 90% + Chốt chặn an toàn 10%)**, kết hợp 3 hãng AI khác nhau ở khâu giải bài:

```mermaid
flowchart TD
    P["config/profile.yaml<br/>(Hồ sơ kỹ năng, ngách, luật an toàn)"] --> B
    A["1. Scanners<br/>Quét GitHub Bounties & Superteam Earn"] --> B["2. Scorer (Gemini Flash - Miễn phí)<br/>Lọc rác, kiểm tra luật AI, chấm điểm 1-10"]
    B -->|Loại kèo khó/cấm AI| X["Bỏ qua"]
    B -->|Top 5 kèo ngon| R["outputs/daily_report.md<br/>(Báo cáo tiếng Việt hàng ngày)"]
    R --> G["3a. Generator (Gemini Pro)<br/>Đọc đề, nghiên cứu, tạo bản nháp"]
    G --> E["3b. Editor (Claude via OpenRouter)<br/>Sửa code sạch / văn phong tự nhiên + chạy test"]
    E --> J["3c. Judge (GPT / DeepSeek via OpenRouter)<br/>Giám khảo độc lập chấm điểm 1-10"]
    J -->|"< 8/10 (Tối đa 2 vòng)"| E
    J -->|">= 8/10 Đạt chuẩn"| H["4. Bạn duyệt 1 chạm<br/>Kiểm tra 2-5 phút -> Nộp bài nhận thưởng"]
```

### Phân vai 3 Model Đa Hãng (Cấu hình linh hoạt qua `config/models.yaml`)

| Vai trò | Hãng / Model đề xuất | Kênh gọi API | Nhiệm vụ chính |
| :--- | :--- | :--- | :--- |
| **Radar Lọc kèo** | **Gemini Flash** | Google AI Studio (Miễn phí) | Quét, dịch & chấm điểm hàng trăm bounty mỗi ngày với chi phí \$0. |
| **Model 1 — Tạo (Generator)** | **Gemini Pro** | Google AI Studio / OpenRouter | Đọc ngữ cảnh dài (toàn bộ tài liệu/repo), lập kế hoạch và viết bản giải pháp đầu tiên. |
| **Model 2 — Sửa (Editor)** | **Claude (Sonnet)** | OpenRouter | Chỉnh sửa code gọn sạch, viết lại tiếng Anh tự nhiên (triệt tiêu văn phong máy móc *AI slop*). |
| **Model 3 — Duyệt (Judge)** | **GPT hoặc DeepSeek** | OpenRouter | Đóng vai giám khảo độc lập, đối chiếu từng yêu cầu đề bài + kết quả test, chấm điểm 1–10. |

---

## 2. Cấu trúc Thư mục Dự án

```text
c:\Users\ADMIN\OneDrive\Documents\Gemini_Bounty_Hunter\
├── PLAN.md                   # File kế hoạch triển khai này
├── config/
│   ├── profile.yaml          # Hồ sơ cá nhân hóa (ngách, trình độ, ngân sách API)
│   └── models.yaml           # Cấu hình chọn model cho từng vai (đổi model không cần sửa code)
├── core/
│   └── llm_router.py         # Bộ điều phối gọi chung Google AI Studio & OpenRouter
├── scanners/
│   ├── github_scanner.py     # Quét GitHub issues có gắn nhãn bounty / thưởng
│   └── superteam_scanner.py  # Quét bounty từ Superteam Earn (Content, Docs, Dev)
├── analyzer/
│   └── gemini_scorer.py      # Dùng Gemini Flash chấm điểm & tóm tắt bằng tiếng Việt
├── worker/                   # (Giai đoạn 2) Pipeline 3 Model Tạo -> Sửa -> Duyệt
│   ├── pipeline.py           # Điều phối vòng lặp (tối đa 2 vòng sửa) + chạy test thật
│   ├── generator.py          # Model 1: Gemini Pro tạo bản nháp
│   ├── editor.py             # Model 2: Claude chỉnh sửa & hoàn thiện
│   └── judge.py              # Model 3: GPT/DeepSeek chấm điểm & phản biện
├── outputs/
│   └── daily_report.md       # Báo cáo top kèo ngon nhất mỗi ngày
├── sandbox/                  # Thư mục cô lập chứa bài làm & log của từng bounty
├── .env.example              # Mẫu cấu hình GEMINI_API_KEY & OPENROUTER_API_KEY
├── requirements.txt          # Các thư viện Python cần thiết
└── main.py                   # File chạy chính
```

---

## 3. Lộ trình Triển khai theo 4 Giai đoạn

### Giai đoạn 0: Chuẩn bị nền tảng (Khoảng 15–30 phút)
- [ ] **Lấy `GEMINI_API_KEY` (Miễn phí)** tại [Google AI Studio](https://aistudio.google.com/apikey) — dùng ngay cho Giai đoạn 1.
- [ ] **Lấy `OPENROUTER_API_KEY`** tại [OpenRouter](https://openrouter.ai/keys) — dùng cho Giai đoạn 2 (có sẵn nhiều model miễn phí để test thử pipeline 3 model trước khi nạp \$5 dùng Claude/GPT thật).
- [ ] **Điền hồ sơ cá nhân hóa (`config/profile.yaml`)**: chọn ngách bounty muốn săn trước (*Viết bài/Tài liệu*, *Nghiên cứu*, *Code Python cơ bản*, hoặc *Tất cả kèo dễ*).
- [ ] *(Để sau)*: Chỉ tạo ví nhận USDC (Phantom / Rabby) khi đã sẵn sàng nộp bài đầu tiên.

### Giai đoạn 1 (MVP): Xây "Radar" Tự động Quét & Chấm điểm Bounty
- [ ] **Xây `core/llm_router.py`**: Bộ gọi API thống nhất hỗ trợ cả Gemini (Google AI Studio) và OpenRouter (chuẩn OpenAI SDK), kèm bộ đếm chi phí & token.
- [ ] **Xây `scanners/github_scanner.py` & `superteam_scanner.py`**: Tự động lấy danh sách bounty thật đang mở.
- [ ] **Xây `analyzer/gemini_scorer.py`**: Dùng **Gemini Flash** đối chiếu với `profile.yaml` để dịch tóm tắt sang tiếng Việt, chấm điểm 1–10, kiểm tra luật AI của dự án, và xếp hạng.
- [ ] **Xuất `outputs/daily_report.md`**: Tự động tạo bảng Top 5 kèo ngon nhất kèm link trực tiếp.

### Giai đoạn 2: Xây Pipeline 3 Model (Tạo → Sửa → Duyệt) trong Sandbox
- [ ] **Xây `worker/generator.py` (Model 1 — Gemini Pro)**: Tạo thư mục cô lập `sandbox/bounty_<id>/`, đọc kỹ yêu cầu và tạo bản nháp v1.
- [ ] **Xây `worker/editor.py` (Model 2 — Claude)**: Đọc bản nháp v1 (hoặc phản hồi từ Giám khảo), sửa code/văn phong cho tự nhiên, sắc sảo; nếu là code thì chạy test thật (`pytest` / `lint`).
- [ ] **Xây `worker/judge.py` (Model 3 — GPT / DeepSeek)**: Nhận *Đề bài gốc + Bài làm + Log test*, chấm điểm theo thang 10 và liệt kê lỗi cụ thể (JSON có cấu trúc).
- [ ] **Xây `worker/pipeline.py`**: Kết nối 3 model thành vòng lặp khép kín **tối đa 2 vòng sửa**, xuất báo cáo cuối cùng (kèm điểm số của Giám khảo và tổng chi phí API đã tiêu) cho bạn duyệt.

### Giai đoạn 3: Tự động hóa hoàn toàn theo lịch & Thông báo 1 chạm
- [ ] **Lên lịch chạy tự động mỗi ngày**: Windows Task Scheduler hoặc `/schedule`.
- [ ] **Tích hợp Telegram Bot (tùy chọn)**: Sáng dậy nhận tin nhắn Top 3 kèo ngon + bản giải đã qua 3 model duyệt sẵn; bạn kiểm tra 2–5 phút rồi bấm nộp.

---

## 4. Nguyên tắc An toàn & Kiểm soát Chi phí (Guardrails)

1. **Không tự động bấm nộp (No Blind Auto-Submit)**: Mọi bài nộp/PR đều qua mắt bạn duyệt để không bao giờ bị khóa tài khoản.
2. **Không cấp quyền tài chính**: Tuyệt đối không lưu mật khẩu email chính, thẻ ngân hàng hay Private Key ví crypto trong thư mục dự án.
3. **Chặn vòng lặp vô hạn & Trần chi phí**: Pipeline 3 model giới hạn cứng **tối đa 2 vòng sửa** và dừng ngay nếu chi phí API cho 1 bounty vượt ngưỡng (ví dụ \$0.50).
4. **Trọng tài kỹ thuật số 1**: Với bounty code, kết quả chạy test thật luôn được đưa vào cho Giám khảo (Model 3) đánh giá, không để AI đoán kết quả.
5. **Minh bạch nguồn AI**: Tự động tuân thủ quy định khai báo AI của từng dự án nếu có yêu cầu.

---

## 5. Tiêu chí Hoàn thành Giai đoạn 1 (MVP)
Chạy 1 lệnh duy nhất:
```bash
python main.py
```
Hệ thống tự động quét bounty thật từ Internet, dùng Gemini Flash chấm điểm theo hồ sơ của bạn, và xuất ra file `outputs/daily_report.md` hiển thị **Top 5 kèo bounty thật đang mở** bằng tiếng Việt dễ hiểu.
