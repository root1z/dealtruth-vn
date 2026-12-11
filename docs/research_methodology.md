# Phương pháp luận Nghiên cứu Kiểm chứng Giảm giá Thực ("DealTruth VN")

## 1. Đặt vấn đề & Định nghĩa Bài toán

Vào các đợt **ngày đôi** (`1.1` … `12.12`), **Payday (`15`, `25`)**, hay **Black Friday**, giá hiển thị trên các sàn thương mại điện tử (Shopee, Lazada, TikTok Shop, Tiki) và chuỗi bán lẻ chính hãng (Thế Giới Di Động, CellphoneS, FPT Shop) thường bị nhiễu bởi 5 dạng biến dạng thông tin. Nếu chỉ đọc `% giảm` của sàn hoặc so sánh với giá ngay hôm trước (`T-1`), người mua không thể trả lời chính xác hai câu hỏi:

1. **Sản phẩm có đang được giảm giá thật hay không?**
2. **Nếu giảm thật (hoặc tăng), mức chênh lệch chính xác so với giá cũ thường ngày là bao nhiêu tiền (`VND`) và bao nhiêu `%`?**

---

## 2. Mô hình 3 Lớp Giá & Đơn vị Hóa Quy cách

### 2.1. Tách 3 lớp giá độc lập

Mỗi điểm quan sát tại thời điểm $t$ của một **biến thể SKU cụ thể (`platform_sku_id`)** phải tách rõ 3 lớp:

1. **Lớp 1 — `selling_price_vnd` (Giá bán hiển thị)**: Giá niêm yết bán ngay trên SKU (đã trừ khuyến mãi trực tiếp, chưa áp mã giảm giá).
2. **Lớp 2 — `effective_public_price_vnd` (Giá thực trả phổ thông — Chuỗi chuẩn để so sánh lịch sử)**:
   $$P_{\text{effective}}(t) = P_{\text{sell}}(t) - V_{\text{shop\_public}}(t) - V_{\text{platform\_public}}(t) + \max\big(0,\, S_{\text{est}}(t) - V_{\text{freeship}}(t)\big)$$
   Trong đó chỉ tính **Shop Voucher công khai** và **Mã sàn đại trà** thỏa điều kiện $P_{\text{sell}}(t) \ge \text{min\_spend}$.
3. **Lớp 3 — `conditional_promo_price_vnd` (Giá ưu đãi có điều kiện / cá nhân)**:
   Giá tối ưu khi áp thêm mã kén tài khoản hoặc điều kiện thanh toán riêng: Shopee Live/Video, hạng Smember/VIP, VNPay-QR, Kredivo, mở thẻ tín dụng mới, hoặc trợ giá **Thu cũ đổi mới**. Lớp này được hiển thị riêng để tối ưu lúc chốt đơn, tuyệt đối **không** trộn vào chuỗi lịch sử chuẩn nhằm tránh sai lệch theo tài khoản hoặc làm giả mức giảm ở các chuỗi bán lẻ.

### 2.2. Chuẩn hóa quy cách & Bảo vệ chữ ký quà tặng (Signature Guard)

Để chống chiêu cắt quà hoặc giảm dung tích/số lượng combo vào ngày đôi:
- Mỗi SKU gắn với `pack_quantity > 0` (mặc định `1.0`, ví dụ `2` cho Combo 2 chai, `150` cho 150ml nếu quy về ml) và tính:
  $$P_{\text{unit}}(t) = \frac{P_{\text{effective}}(t)}{\text{pack\_quantity}}$$
- Mọi quà tặng kèm được chuẩn hóa thành `gift_signature = SHA256(sorted_normalized_gifts)[:16]`. Khi `gift_signature` hoặc `pack_quantity` tại ngày sale khác với chuỗi nền ngày thường, hệ thống bật cờ `GIFT_OR_BUNDLE_CHANGED` và **không** tự ý trừ giá trị tiền của quà do shop tự định giá.

---

## 3. Thuật toán Ước lượng "Giá cũ chuẩn" (Dual-Anchor Baseline)

### 3.1. Cửa sổ ngày thường sạch ($W_{\text{base}}$)

Cho chuỗi các khoảng trạng thái $(t_i^{\text{start}}, t_i^{\text{end}}, P_i, c_i)$ trong 90 ngày gần nhất trước $T_{\text{now}}$:
- Trọng số thời lượng hiệu lực: $\Delta t_i = \min(t_i^{\text{end}} - t_i^{\text{start}}, 48\text{ giờ})$ (giới hạn trần 48h để một giai đoạn mất kết nối không chi phối toàn bộ phân phối).
- Trọng số tổng hợp của mỗi khoảng: $w_i = \Delta t_i \times c_i$, với $c_i = 1.0$ cho dữ liệu tự ghi nhận (`extension_capture`, `worker_api`, `worker_html`) và $c_i = 0.65$ cho dữ liệu nhập bù từ nguồn công khai (`backfill_import`).
- **Chế độ đủ lịch sử ($\ge 21$ ngày quan sát sạch)**: Loại bỏ hoàn toàn vùng tiền chiến dịch $[T_{\text{now}} - 14\text{d}, T_{\text{now}}]$ và loại bỏ các ngày chiến dịch cố định (ngày đôi `d.d`, Payday `15`/`25`, `Black Friday`).
- **Chế độ Cold-Start ($7\text{–}20$ ngày quan sát, ví dụ giai đoạn 12 ngày trước 12.12)**: Giữ lại cửa sổ ngoài 7 ngày gần nhất $[T_{\text{now}} - 90\text{d}, T_{\text{now}} - 7\text{d}]$ (nếu có) hoặc loại bỏ điểm vượt phân vị $85\%$ (Upper Winsorization) khi cửa sổ $< 14$ ngày để triệt tiêu các đỉnh bơm giá T-7.

### 3.2. Hai mốc neo song hành (Dual-Anchor)

1. **Giá cũ ngày thường chuẩn (`P_old_normal`)**:
   - **Time-Weighted Mode**: Gom cụm các mức giá nằm trong biên độ $\pm 1\%$ quanh tâm cụm. Nếu cụm phổ biến nhất chiếm $\ge 45\%$ tổng trọng số thời gian $W_{\text{base}}$, lấy trung vị có trọng số của cụm đó làm `P_old_normal` (phản ánh sát nhất "giá bán thường ngày" của shop).
   - **Time-Weighted Median** (Fallback khi giá biến thiên liên tục): Giá trị phân vị $50\%$ theo trọng số $w_i$.
2. **Đáy 30 ngày & Đáy 90 ngày (`P_min_30d`, `P_min_90d`)**:
   - `P_min_30d` $= \min_{t \in [T_{\text{now}} - 30\text{d}, T_{\text{now}} - 1\text{s}]} P_{\text{effective}}(t)$ (theo chuẩn chống bơm giá ngắn hạn tương tự EU Omnibus Directive).
   - `P_min_90d` $= \min_{t \in [T_{\text{now}} - 90\text{d}, T_{\text{now}} - 1\text{s}]} P_{\text{effective}}(t)$ (kiểm chứng xem mức giá hiện tại có lập đáy quý hay chưa).

### 3.3. Đo chênh lệch & Phân rã nguồn gốc giảm giá

$$\Delta_{\text{VND}} = P_{\text{effective}}(T_{\text{now}}) - P_{\text{old\_normal}}, \qquad \Delta_{\%} = \frac{\Delta_{\text{VND}}}{P_{\text{old\_normal}}} \times 100\%$$

Phân rã đóng góp giảm giá:
$$\Delta_{\text{VND}} = \underbrace{\big(P_{\text{sell}}(T_{\text{now}}) - P_{\text{sell\_normal}}\big)}_{\text{Thay đổi từ giá bán Shop}} + \underbrace{\big(V_{\text{net\_normal}} - V_{\text{net\_now}}\big)}_{\text{Thay đổi từ Voucher \& Freeship}}$$

---

## 4. Phân loại 5 Bẫy Giảm Giá Ảo & Nhãn Kết Luận

| Mã bẫy | Điều kiện định lượng phát hiện |
| :--- | :--- |
| `T1_MSRP_INFLATION` | `original_price_vnd > 1.15 * P_old_normal` xuất hiện trên $\ge 80\%$ thời lượng nền sạch |
| `T2_PUMP_AND_DROP` | Tồn tại đỉnh giá trong vùng $[T_{\text{now}} - 14\text{d}, T_{\text{now}} - 2\text{d}]$ đạt $\ge 1.10 \times P_{\text{old\_normal}}$, trong khi $\Delta_{\%} > -4\%$ |
| `T3_VOUCHER_OFFSET` | Giá bán `selling_price` tăng $\ge +4\%$ so với `selling_price_normal` và tăng shop voucher $\ge 50\%$ phần giá tăng, khiến $\Delta_{\%} > -3\%$ |
| `T4_BAIT_SKU_DRIFT` | Đổi `pack_quantity` / `gift_signature` so với nền ngày thường, hoặc biến thể có giá $< 0.35 \times \text{median}(\text{các SKU cùng listing})$ |
| `T5_CONDITIONAL_MASK` | Phát hiện điều kiện ràng buộc (`Thu cũ`, `VNPay`, `Kredivo`, `Mở thẻ`, `Trả góp`, `Smember`) đẩy giá hiển thị thấp hơn giá mua phổ thông $\ge 5\%$ |

### Quy tắc phân loại Kết luận (`DealVerdict`)

1. **`INSUFFICIENT_HISTORY`**: Thời lượng quan sát sạch $< 7$ ngày và chưa có backfill/cross-shop.
2. **`FAKE_DISCOUNT_PUMP_AND_DROP`**: Bẫy `T2_PUMP_AND_DROP` kích hoạt (bất kể sàn gắn nhãn giảm sâu bao nhiêu so với giá tuần trước).
3. **`GENUINE_DEEP_DEAL`**: $\Delta_{\%} \le -10\%$ **và** $|\Delta_{\text{VND}}| \ge 15.000\text{đ}$ **và** $P_{\text{effective}}(T_{\text{now}}) \le 1.02 \times P_{\text{min\_90d}}$ (và không bị bẫy cắt quà/giảm quy cách nghiêm trọng).
4. **`GENUINE_MODEST_DEAL`**: $-10\% < \Delta_{\%} \le -4\%$ **và** $|\Delta_{\text{VND}}| \ge 10.000\text{đ}$ (hoặc thỏa ngưỡng giảm sâu nhưng vẫn đắt hơn đáy 90 ngày $> 2\%$).
5. **`OVERPRICED_VS_HISTORY`**: $\Delta_{\%} > +3\%$ (đắt hơn ngày thường, thường do cắt voucher thường ngày hoặc hết quà).
6. **`NO_REAL_DISCOUNT`**: Còn lại (chênh lệch nằm trong vùng nhiễu $[-4\%, +3\%]$ hoặc lệch $< 10.000\text{đ}$).

---

## 5. Giao thức Thử nghiệm Thực nghiệm & Chỉ tiêu Nghiệm thu

- **Tập mẫu thực địa (`research/seed_watchlist.yaml`)**: 40 SKU cân bằng giữa 20 SKU Công nghệ/Gia dụng (đo chéo qua các chuỗi bán lẻ) và 20 SKU Mỹ phẩm/FMCG (đo mạnh voucher & combo/gift drift) theo dõi qua các mốc **30/11 → 12.12 → 15.12 → 25.12 → 01.01**.
- **Bộ Benchmark chuẩn (`research/benchmark_dataset.json`)**: 60 kịch bản gắn nhãn thủ công bao gồm đủ 5 bẫy, cold-start 12 ngày và voucher cộng dồn.
- **Ngưỡng đạt chuẩn nghiệm thu**:
  - `Macro-F1 >= 0.90` trên tập 60 kịch bản phân loại.
  - `Recall >= 0.95` cho lớp `FAKE_DISCOUNT_PUMP_AND_DROP`.
  - `MAPE <= 3.0%` khi có lịch sử $\ge 21$ ngày, và `MAPE <= 5.0%` trong kịch bản Cold-Start 12 ngày.
