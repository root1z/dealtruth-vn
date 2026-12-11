# Báo cáo Thực nghiệm & Đánh giá Benchmark — DealTruth VN

## 1. Tổng hợp Chỉ số Đánh giá Tự động (60 Kịch bản Chuẩn)

- **Tổng số kịch bản kiểm thử**: `60`
- **Accuracy tổng thể**: `100.00%`
- **Macro-F1 Score**: `1.0000` (Mục tiêu `>= 0.90`: `ĐẠT`)
- **Recall bẫy T2_PUMP_AND_DROP**: `100.00%` (Mục tiêu `>= 95%`: `ĐẠT`)
- **MAPE ước lượng Giá cũ (Đủ lịch sử >= 21d)**: `0.047%` (Mục tiêu `<= 3.0%`: `ĐẠT`)
- **MAPE ước lượng Giá cũ (Cold-Start 12d / Backfill)**: `0.015%` (Mục tiêu `<= 5.0%`: `ĐẠT`)

## 2. Hiệu năng theo từng Nhãn Kết luận (`DealVerdict`)

| Nhãn kết luận | Số mẫu | Precision | Recall | F1-Score |
| :--- | ---: | ---: | ---: | ---: |
| `GENUINE_DEEP_DEAL` | 12 | 1.0000 | 1.0000 | 1.0000 |
| `GENUINE_MODEST_DEAL` | 10 | 1.0000 | 1.0000 | 1.0000 |
| `NO_REAL_DISCOUNT` | 12 | 1.0000 | 1.0000 | 1.0000 |
| `FAKE_DISCOUNT_PUMP_AND_DROP` | 12 | 1.0000 | 1.0000 | 1.0000 |
| `OVERPRICED_VS_HISTORY` | 8 | 1.0000 | 1.0000 | 1.0000 |
| `INSUFFICIENT_HISTORY` | 6 | 1.0000 | 1.0000 | 1.0000 |

## 3. Hiệu năng phát hiện 5 Bẫy Giảm giá Ảo

| Mã bẫy | TP | FP | FN | Precision | Recall |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `T1_MSRP_INFLATION` | 20 | 0 | 0 | 1.0000 | 1.0000 |
| `T2_PUMP_AND_DROP` | 14 | 0 | 0 | 1.0000 | 1.0000 |
| `T3_VOUCHER_OFFSET` | 4 | 0 | 0 | 1.0000 | 1.0000 |
| `T4_BAIT_SKU_DRIFT` | 6 | 0 | 0 | 1.0000 | 1.0000 |
| `T5_CONDITIONAL_MASK` | 2 | 0 | 0 | 1.0000 | 1.0000 |

## 4. Tập mẫu Theo dõi Thực địa (`seed_watchlist.yaml`)

- **Nhóm sản phẩm đối chiếu chéo (Canonical Groups)**: `10`
- **Tổng số Listing theo dõi trên sàn/chuỗi**: `40`
- **Phân bổ ngành hàng**: `{"tech_appliance": 20, "cosmetics_fmcg": 20}`
- **Phân bổ theo sàn/chuỗi**: `{"tiki": 9, "cellphones": 5, "tgdd": 2, "fptshop": 2, "shopee": 10, "lazada": 7, "tiktok_shop": 5}`
