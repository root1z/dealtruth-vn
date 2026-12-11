# DealTruth VN — Kiểm chứng Giảm giá Thực & Theo dõi Giá Ngày Đôi

Hệ thống nghiên cứu định lượng và công cụ thực tế giúp xác định chính xác vào các ngày đôi (`1.1`–`12.12`) hoặc Payday liệu một sản phẩm trên sàn TMĐT Việt Nam (**Shopee, Lazada, TikTok Shop, Tiki**) và chuỗi bán lẻ chính hãng (**Thế Giới Di Động, CellphoneS, FPT Shop**) có đang giảm giá thật hay giảm giá ảo, cùng mức chênh lệch chính xác so với giá cũ thường ngày.

## Tài liệu & Kiến trúc
- Phương pháp luận & Mô hình toán học: `docs/research_methodology.md`
- Bộ 40 SKU mẫu cân bằng: `research/seed_watchlist.yaml`
- Đánh giá Benchmark: `uv run python research/evaluate_engine.py --dataset research/benchmark_dataset.json`

## Khởi chạy nhanh (Local Development)

1. Cài đặt Python dependencies & chạy kiểm thử:
   ```bash
   uv sync --group dev
   uv run pytest -v
   ```
2. Khởi chạy Backend API (SQLite local fallback khi phát triển hoặc PostgreSQL qua Docker):
   ```bash
   cp .env.example .env
   uv run uvicorn dealtruth.api.app:create_app --factory --reload --port 8000
   ```
3. Khởi chạy Web Dashboard:
   ```bash
   npm --prefix apps/web install
   npm --prefix apps/web run dev
   ```
4. Build Chrome Extension (MV3):
   ```bash
   npm --prefix apps/extension install
   npm --prefix apps/extension run build
   ```
   Sau đó nạp thư mục `apps/extension/dist` tại `chrome://extensions` (Developer Mode -> Load unpacked).

## Triển khai Docker/VPS 24/7

```bash
cp .env.example .env
# Cập nhật POSTGRES_PASSWORD, EXT_INGEST_TOKEN, TELEGRAM_BOT_TOKEN, DATA_DIR
docker compose up -d --build
```
