# Bộ Vận Hành Thực Địa Phase B — DealTruth VN (`0đ`, Zero Code)

> Toàn bộ tệp trong thư mục này được xuất trực tiếp từ hệ thống Docker local đang chạy (`127.0.0.1:8000` + PostgreSQL) vào ngày `11/12/2026`, không sửa bất kỳ file giao diện, extension hay benchmark nào theo đúng Spec §2.4.

## Danh mục tệp sẵn sàng sử dụng

| Tệp | Thuộc Task | Công dụng chính |
|---|---|---|
| [task5_commercial_rights_checklist.md](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/task5_commercial_rights_checklist.md) | **Task 5** (Ngày 1–9) | Test giỏ hàng vàng TikTok (`NATIVE_CART_UNLOCKED`), đăng ký Shopee Affiliate cá nhân (`s.shopee.vn`), mốc nền & SQL kiểm toán giá 7 ngày (`15–16/12/2026`). |
| [task6a_telegram_deal_pack.md](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/task6a_telegram_deal_pack.md) | **Task 6A & 6B** (Ngày 3–14) | Checklist dọn kênh `@affconsole`, **12 bài Telegram copy-paste** đã gắn `utm_content=exp_tg_tech_d14` & `OPP_05`, **6 bài thảo luận FB/Threads**, **3 kịch bản video 30–60s** (nếu mở giỏ). |
| [exp_tg_tech_d14_links.json](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/exp_tg_tech_d14_links.json) | **Task 6A** | Dữ liệu thô 10 link CellphoneS `exp_tg_tech_d14`, 4 link `OPP_05`, bảng tính trả góp 4 mức giá & `broadcast-preview`. |
| [`cards/`](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/cards/) | **Task 6A** | **10 ảnh Deal Card PNG riêng từng SKU** sẵn để đính kèm khi đăng Telegram *(chú ý không dùng `broadcast_roundup_preview.png` vì CellphoneS chưa có mã voucher)*. |
| [dealtruth_b2b_sample_brief.png](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/dealtruth_b2b_sample_brief.png) | **Task 7 Step 1** | Ảnh báo cáo B2B 1 trang xuất từ 120 mốc giá thật (`06–11/12/2026`), gửi trực tiếp qua Zalo/LinkedIn/Messenger. |
| [dealtruth_b2b_cross_shop_matrix.csv](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/dealtruth_b2b_cross_shop_matrix.csv) | **Task 7 Step 1** | Ma trận so sánh 7 nhóm SKU đa sàn (CellphoneS, FPT Shop, TGDĐ, Tiki Trading), UTF-8 BOM cho Excel VN. |
| [dealtruth_b2b_price_history_14d.csv](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/dealtruth_b2b_price_history_14d.csv) | **Task 7 Step 1** | 120 dòng lịch sử biến động giá thật 14 ngày từ `price_intervals` (kèm bản chuẩn `/tmp/dealtruth_b2b_sample_14d.csv`). |
| [task7_b2b_outreach_kit.md](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/task7_b2b_outreach_kit.md) | **Task 7 Step 2–3** | Hướng dẫn tìm 25–30 khách B2B & 3 mẫu tin nhắn tiếng Việt áp dụng câu hỏi *Mom Test* chốt thử `99k–199k/tháng`. |
| [task7_b2b_crm_tracker.csv](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/task7_b2b_crm_tracker.csv) | **Task 7 Step 2–3** | Bảng theo dõi 30 dòng khách hàng tiềm năng để chấm cổng `>= 15` cuộc hỏi và `>= 3` khách trả tiền. |
| [task8_kpi_gate_tracker.csv](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/task8_kpi_gate_tracker.csv) | **Task 8** (Ngày 30 & 45–60) | Bảng chấm điểm `Pending EPC_adj >= 400đ/click` (D30) và `Approved / Pending >= 65%` (D45–60). |

## Nhịp vận hành hàng ngày cho bạn (15–20 phút/ngày)

1. **Giữ local Docker quét đều (`0đ`):** Khi bật máy tính, Docker tự chạy worker; nếu máy mới mở lại sau khi ngủ, gọi một nhịp quét tay (không self-click):
   `curl --noproxy '*' -sS -X POST http://127.0.0.1:8000/api/v1/worker/poll-now -H "Authorization: Bearer <EXT_INGEST_TOKEN>"`
2. **Ngày 1–3:** Hoàn tất test giỏ hàng vàng TikTok + nộp hồ sơ Shopee Affiliate cá nhân theo `task5_commercial_rights_checklist.md`.
3. **Ngày 3–14:** Dọn tên/bio kênh `@affconsole`, đăng 3 bài đầu + 10 bài tiếp theo trong `task6a_telegram_deal_pack.md`, kéo người thật từ Facebook/Threads (không rải link affiliate thẳng lên bài Facebook).
4. **Ngày 7–21:** Gửi [dealtruth_b2b_sample_brief.png](file:///home/quangkhanh/Sale_ecomm/exports/phase_b/dealtruth_b2b_sample_brief.png) + CSV cho 25–30 shop/brand/KOC theo `task7_b2b_outreach_kit.md`, cập nhật đủ 15+ cuộc hỏi vào `task7_b2b_crm_tracker.csv`.
5. **Ngày 30 & Ngày 45–60:** Điền số liệu thực tế từ AccessTrade (`utm_content = exp_tg_tech_d14`) và chuyển khoản B2B vào `task8_kpi_gate_tracker.csv` để chốt quyết định **GO / PIVOT / KILL**.
