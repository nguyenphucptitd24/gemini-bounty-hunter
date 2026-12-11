# Gemini Bounty Hunter (Đầy đủ 3 Giai đoạn)

## 1. Cài đặt ban đầu
```powershell
cd "$env:USERPROFILE\OneDrive\Documents\Gemini_Bounty_Hunter"
pip install -r requirements.txt
```
Sao chép `.env.example` thành `.env` và điền:
- `GEMINI_API_KEY`: Lấy miễn phí tại https://aistudio.google.com/apikey
- `OPENROUTER_API_KEY` *(tùy chọn)*: Lấy tại https://openrouter.ai/keys để chạy 3 hãng thật (Gemini + Claude + GPT/DeepSeek).
- `TELEGRAM_BOT_TOKEN` & `TELEGRAM_CHAT_ID` *(tùy chọn)*: Nhắn `@BotFather` (tạo bot lấy token) và `@userinfobot` (lấy chat ID) để nhận báo cáo kèo ngon mỗi sáng qua Telegram.

## 2. Các lệnh sử dụng hàng ngày
- **Quét & chấm điểm Top 5 kèo ngon nhất (+ gửi Telegram nếu đã cấu hình)**:
  ```powershell
  python main.py
  ```
- **Giải tự động kèo số 1 bằng Pipeline 3 Model (Tạo → Sửa → Duyệt)**:
  ```powershell
  python main.py --solve 1
  ```
- **Dọn sạch thư mục `sandbox/` để tránh chật máy**:
  ```powershell
  python main.py --clean          # Xóa toàn bộ sandbox
  python main.py --clean --keep 2 # Chỉ giữ lại 2 kèo mới nhất
  ```
  *(Lưu ý: Hệ thống cũng tự động giữ tối đa 5 kèo gần nhất mỗi khi bạn chạy `--solve`.)*

## 3. Bật chạy tự động lúc 08:00 sáng mỗi ngày (Windows)
Chạy đúng 1 lệnh trong PowerShell:
```powershell
powershell -ExecutionPolicy Bypass -File .\setup_daily_schedule.ps1
```
Nếu muốn tắt lịch tự động sau này:
```powershell
Unregister-ScheduledTask -TaskName "GeminiBountyHunterDaily" -Confirm:$false
```
