# Bộ Quy Chuẩn Tổ Chức & Vận Hành Phòng Kinh Doanh (Business Department SOP) — DealTruth VN

> **Ngày ban hành:** `2026-12-12` (UTC) | **Phạm vi áp dụng:** Toàn bộ dự án DealTruth VN (`/home/quangkhanh/Sale_ecomm`), điều phối trực tiếp giữa **Phòng Business** và **Kỹ thuật / Sản phẩm**  
> **Tài liệu liên kết chuẩn:** `research/external_market_dossier_2026.md`, `docs/keep_kill_pivot_audit.md`, `docs/dealtruth_vn_3tier_business_strategy.md`

---

## 1. Hiến chương & Nguyên tắc Vận hành Cốt lõi (`Charter & Principles`)

Phòng Business được thành lập nhằm chấm dứt tình trạng **"phát triển kỹ thuật vượt trước nhu cầu thị trường"** (hệ thống có **`86,319`** dòng mã nguồn, kiểm thử và tài liệu dự án trong `164` tệp tracked chính — hoặc `95,212` dòng nếu tính cả thư mục `.agents/` trừ `live-browser.js` & `uv.lock` — trong đó riêng UI/Extension chiếm `~14,000+` dòng nhưng doanh thu `0đ`, `0` click người dùng thật). Mọi hoạt động của dự án tuân thủ `5` nguyên tắc bất biến:

1. **Chống "Sản phẩm Rác" từ gốc (`Build-Only-After-Demand-Proof`):** Tuyệt đối không viết code sản phẩm mới, UI/CSS mới, schema multi-tenant hay tích hợp API thương mại trước khi chứng minh nhu cầu trả tiền thật qua kiểm thử thủ công (`Concierge / Mom Test / exports/phase_b/`).
2. **Bằng chứng bên ngoài đi trước (`Evidence-First`):** Mọi giả định về quy mô thị trường, giá đối thủ, hoa hồng sàn và chi phí hạ tầng phải truy vết về nguồn độc lập có URL kiểm chứng được (không dùng số liệu tự suy đoán hay bộ dữ liệu tổng hợp nội bộ `benchmark_dataset.json` để quyết định đầu tư).
3. **Kỷ luật Đơn vị Kinh tế (`Unit-Economics-Gated Execution`):** Mọi sáng kiến phải giải trình được bằng đại số: `ARPA ròng`, `COGS biến đổi`, `Biên lợi nhuận gộp >= 70%` (cho SaaS/API), `CAC Payback < 6–9` tháng và `LTV:CAC >= 3:1` (giai đoạn đầu tối thiểu `2.5:1`).
4. **Thực tế nguồn lực & Pháp lý 2026:** Không lập kế hoạch dựa trên chiến dịch/API chưa được duyệt (`Shopee/Tiki/Lazada CPS`, `SHOPEE_AFF_APP_ID`, hợp đồng ngân hàng trực tiếp) nếu chưa có phương án thay thế khả dụng ngay; tuân thủ tuyệt đối Luật TMĐT `122/2025/QH15`, Luật BVDLCN `91/2025/QH15` (`minimal-B2B-contact-PII` + Điều 20 xuyên biên giới), Luật QC `75/2025/QH15`, Thông tư `17/83`, HĐĐT `123/2020` & `70/2025` (`Công ty TNHH` cho `Hóa đơn GTGT`) và quy định thuế `01/10/2026`.
5. **Quyền phủ quyết cắt bỏ (`Kill-Switch Authority`):** Bộ phận Kiểm soát Chống Lãng phí có quyền dừng ngay mọi nhánh code, chiến dịch hoặc tính năng không vượt ngưỡng Stage-Gate mà không cần chờ "hoàn thiện cho đẹp".

---

## 2. Cơ cấu Vai trò Phòng Business & Ma trận RACI Phối hợp Liên phòng ban

*(Lưu ý thực tế triển khai: Ở giai đoạn tinh gọn 1 người vận hành, tổng quỹ giờ tối đa `30–35h/tuần` được chia tuần tự theo pha trong Chiến lược Mục 1.6 & 2.6 — không mở song song nhiều mặt trận kỹ thuật + outreach trong Tuần 1 — và **khi ra quyết định đầu tư/cắt bỏ phải tách biệt mũ tư duy**, đặc biệt vai trò #5 Phản biện Cắt bỏ không được kiêm chung lúc tự duyệt đề xuất của chính mình).*

### 2.1 Mô tả 5 Vai trò Chuyên môn

| # | Vai trò | Trách nhiệm cốt lõi | Đầu ra (Deliverables) sở hữu | Quyền hạn |
|---|---|---|---|---|
| **R1** | **Trưởng phòng Kinh doanh & Chiến lược** (`Business Lead / Strategist`) | Điều phối lộ trình 3 tầng, phân bổ ngân sách VPS/proxy/giờ công kỹ thuật, chủ trì rà soát Stage-Gate chuyển tầng. | `docs/dealtruth_vn_3tier_business_strategy.md`, Kế hoạch 30–90 ngày, Quyết định `GO / HOLD / PIVOT`. | Phê duyệt ưu tiên backlog; cấp vốn cho sáng kiến vượt Cổng SOP-01. |
| **R2** | **Chuyên viên Nghiên cứu Thị trường & Đối thủ** (`External Market & Competitive Intel Researcher`) | Quét dữ liệu ngoài định kỳ (YouNet ECI, Metric, đối thủ B2C/B2B, bảng giá API/Proxy/VPS, thay đổi chính sách sàn), kiểm toán & đính chính tài liệu nội bộ lỗi thời. | `research/external_market_dossier_2026.md`, Báo cáo cập nhật sai lệch (`Audit vs. Repo`). | Yêu cầu dừng hoặc sửa chiến lược nếu giả định thị trường bị thực tế phản bác. |
| **R3** | **Chuyên viên Phân tích Đơn vị Kinh tế & Giá** (`Unit Economics & Monetization Analyst`) | Vận hành mô hình Bear/Base/Bull & độ nhạy 3×3, thiết kế cấu trúc gói giá/chống churn (`<$50/mo` churn cliff), đối chiếu số liệu `affiliate_clicks` & chuyển khoản thực nhận với mô hình `affiliate_economics.py`. | Bảng Unit Economics 3 tầng, cập nhật `exports/phase_b/task8_kpi_gate_tracker.csv`. | Chặn mọi gói cước có biên gộp âm (vd: dùng Playwright cho gói `<500k đ/tháng`). |
| **R4** | **Phụ trách Tăng trưởng, Đối tác & Pháp lý 2026** (`Growth, Partnerships & 2026 Compliance Lead`) | Mở khóa quyền thương mại (`s.shopee.vn`, TikTok Showcase, đối tác B2B/Aggregator), vận hành kênh `@affconsole` & Mom Test B2B (`exports/phase_b/`), đảm bảo tuân thủ Luật `122/2025`, `91/2025`, `75/2025`, Thuế `10%`, NHNN. | `task5_*`, `task6a_*`, `task7_b2b_crm_tracker.csv`, Hồ sơ công bố `/chinh-sach` & lưu trữ chứng cứ snapshot. | Từ chối xuất bản nội dung/API vi phạm PII, link `0đ` hoặc thiếu bằng chứng so sánh. |
| **R5** | **Kiểm soát viên Chống Lãng phí / Cổng Cắt Bỏ** (`Anti-Waste / Kill-Gate Reviewer — Independent Challenger`) | Thẩm định độc lập theo SOP-01 & SOP-02, kiểm tra nhánh Git/UI phình to không gắn doanh thu, rà soát Hard-Ban List và kích hoạt lệnh đóng băng/hủy bỏ. | `docs/keep_kill_pivot_audit.md`, Phiếu chấm điểm SOP-01, Lệnh đóng băng nhánh / Sunset. | **Quyền phủ quyết (Veto)** mọi PR/nhánh UI chưa qua cổng SOP-01 hoặc vi phạm Hard-Ban. |

### 2.2 Ma trận Phối hợp RACI (`Business` ↔ `Kỹ thuật / Sản phẩm`)
*Quy ước: **R** = Thực thi chính, **A** = Chịu trách nhiệm cuối (duy nhất 1), **C** = Tham vấn bắt buộc, **I** = Được thông báo.*

| Quyết định / Quy trình | R1 Business Lead | R2 Market Intel | R3 Unit Econ | R4 Growth & Legal | R5 Kill-Gate Reviewer | Kỹ thuật / Sản phẩm (Eng) |
|---|---|---|---|---|---|---|
| Đề xuất & duyệt tính năng/sản phẩm mới (`SOP-01`) | **A** | **C** | **C** | **C** | **C (Veto)** | **R** (chỉ sau khi pass Gate) |
| Chốt giá bán, gói cước, ngưỡng token-bucket API | **A** | **C** | **R** | **C** | **C** | **I / C** (ước lượng COGS) |
| Vá lỗi đo lường P0 (`/go/`, khóa route admin, bỏ `?sim=1`) | **A** | **I** | **C** | **R** (nghiệm thu) | **C** | **R** |
| Mở khóa nhánh mới / Merge UI (`feat/*`) (`SOP-02`) | **C** | **I** | **I** | **C** | **A (Veto)** | **R** |
| Cắt bỏ / Đóng băng tính năng rác (`SOP-02`) | **A** | **C** | **C** | **I** | **R** | **R** (thực thi dọn dẹp) |
| Làm mới dữ liệu thị trường & chính sách (`SOP-03`) | **A** | **R** | **C** | **C** | **I** | **I** |
| Chuyển tầng Stage-Gate (`T1 → T2 → T3`) (`SOP-04`) | **A** | **C** | **R** | **R** | **C (Veto)** | **C** |
| Ký duyệt tuân thủ Pháp lý 2026 & Bảo mật PII | **C** | **I** | **I** | **A / R** | **C** | **R** (triển khai kỹ thuật) |

---

## 3. Quy trình Nghiệp vụ Chuẩn (`Standard Operating Procedures`)

### SOP-01: Quy trình Thẩm định Tính năng / Sản phẩm Mới (`Anti-Waste New Initiative Gate`)

**Mục tiêu:** Ngăn chặn 100% việc viết code cho ý tưởng chưa kiểm chứng nhu cầu, sai đơn vị kinh tế hoặc đi lại con đường cũ đã chết.

1. **Bước 1 — Hồ sơ Nhu cầu & Định vị ICP (Do R1 + R4 lập):**
   - Điền **Template A (One-Pager)**: chỉ rõ khách hàng trả tiền là ai, nỗi đau gì, thuộc Tầng 1/2/3 nào, và trích ít nhất `2` mã `[EXT-XX]` chứng minh mô hình đó đang sống ở VN/quốc tế năm 2026.
2. **Bước 2 — Kiểm tra Danh sách Cấm & Pháp lý 2026 (Do R5 + R4 kiểm):**
   - Đối chiếu với `Master Hard-Ban List` (`docs/keep_kill_pivot_audit.md` Mục 4). Nếu chạm **bất kỳ điều cấm nào** (web mã giảm giá Shopee đại trà, Chrome Extension B2C, Cashback, Paid Ads link phổ thông, Playwright mass-crawl cho gói `<500k`, Checkout Bot tự động, lưu PII người mua) → **TỪ CHỐI NGAY LẬP TỨC (Auto-Reject)**.
3. **Bước 3 — Kiểm định Đơn vị Kinh tế Sơ bộ (Do R3 tính):**
   - Áp dụng đúng công thức chuẩn trong `docs/dealtruth_vn_3tier_business_strategy.md`:
     - $ARPA_{net} = ARPA_g \times (1 - \tau)$
     - $CM = ARPA_{net} - COGS_{var}$ ; $\text{Gross Margin (\%)} = \frac{CM}{ARPA_{net}} \times 100$
     - $\text{CAC Payback} = \frac{CAC}{CM}$ ; $\text{LTV} = \frac{CM}{c} \times \kappa$ ; $\text{LTV:CAC} = \frac{\text{LTV}}{CAC}$
   - **Ngưỡng sàn bắt buộc (Base):** `Gross Margin >= 70%` (SaaS/API) hoặc `Net EPC >= 400đ/click` (Tầng 1), `Payback <= 6–9` tháng, `LTV:CAC >= 2.5:1` (khuyến nghị `>= 3:1`). Không đạt → trả về chỉnh cấu trúc giá/COGS.
4. **Bước 4 — Thử nghiệm Thủ công Không Viết Code (`Zero-Code Concierge Test`):**
   - Bắt buộc chạy trước kiểm thử thực tế bằng công cụ có sẵn (`Telegram`, `Google Sheet`, `exports/phase_b/`, `PDF/CSV` xuất tay) trên ít nhất `15` lượt tiếp xúc hoặc `100` click thật.
   - Chỉ khi đạt kết quả tối thiểu — **Tầng 1:** `Pending EPC_adj >= 400đ/click` trên `>= 200–300` click thật; **Tầng 2 (mở khóa code multi-tenant):** `>= 3` khách Brand/Agency trả phí (`>= 699,000đ/tháng`) **HOẶC** `>= 2,000,000đ/tháng` MRR thu thật qua `2` tháng liên tiếp (không tính `3` pilot giá rẻ `99k–199k`); **Tầng 3:** đạt cổng Tầng 2 + `>= 3` dev Sandbox sẵn sàng trả phí — mới được mở Ticket kỹ thuật.
5. **Bước 5 — Chấm điểm & Phê duyệt Cổng (R5 chấm theo Template B):**
   - Tổng điểm trên `Template B` phải đạt **`>= 75 / 100`**, không có tiêu chí liệt (`0` điểm ở Pháp lý/PII hoặc Quyền thương mại khả dụng). Nếu đạt → R1 + R5 đồng ký cấp quyền cho Kỹ thuật lập trình phạm vi tối thiểu (MVP).

---

### SOP-02: Quy trình Cắt bỏ Tính năng Rác & Đóng băng Nhánh (`Keep / Kill / Pivot & Branch Freeze Protocol`)

**Mục tiêu:** Đóng băng hoặc xóa bỏ kịp thời các tính năng không tạo giá trị và ngăn lặp lại sự cố nhánh `feat/compare-board-v1` (sinh `+857/-18` dòng CSS/UI chưa commit khi doanh thu bằng `0đ`).

1. **Ngưỡng Kích hoạt Lệnh `KILL` hoặc `FREEZE`:**
   - **Tín hiệu thị trường/doanh thu:** Tính năng chạy `>= 30` ngày (hoặc `>= 300` click / `>= 15` cuộc hỏi B2B) mà doanh thu = `0đ`, `Approved EPC < 200đ/click`, hoặc `< 1` khách trả tiền.
   - **Tín hiệu kỹ thuật lãng phí:** Nhánh mới phình quá `> 200` dòng UI/CSS hoặc giữ thay đổi chưa commit (`unstaged`) quá `> 3` ngày làm việc mà chưa gắn với Ticket đã qua `SOP-01`.
   - **Tín hiệu phụ thuộc/rủi ro:** Chiến dịch đối tác ngừng duyệt/cắt hoa hồng >50% hoặc phát hiện rò rỉ link `0đ` / sai lệch pháp lý 2026.
2. **Quy tắc Quản trị Nhánh (`Branch-Freeze Governance`):**
   - **Mọi nhánh `feat/*` đụng vào Frontend (`apps/web/`, `apps/extension/`) hoặc Schema DB (`db/schema.py`)** bắt buộc gắn mã `SOP01-Gate-ID` trong mô tả PR.
   - **Cấm để code UI/CSS `unstaged` quá `72` giờ:** Hoặc commit gọn sau khi đã vá tracking `/go/` và đóng băng tiếp, hoặc `git stash` / hủy bỏ nếu không qua `SOP-01`.
   - Khi một bề mặt đã bị gắn nhãn **`ĐÓNG BĂNG (FREEZE)`** trong `keep_kill_pivot_audit.md` (như `PreviewApp`, `/ops`, `.stitch/`, `entity_resolution.py`), **tuyệt đối không mở PR thêm tính năng/thẩm mỹ** cho bề mặt đó (chỉ được sửa lỗi bảo mật/tracking P0).
3. **Checklist 5 Bước Thanh lý Tính năng (`Sunset Checklist`):**
   - `[1]` **Ngắt đầu vào công khai:** Ẩn tab/route/lệnh Bot dẫn tới tính năng bị cắt (vd: ẩn voucher Shopee/Tiki `0đ`, tắt `?sim=1`, khóa `/api/v1/research/*`).
   - `[2]` **Bảo toàn đo lường & chuyển hướng:** Nếu còn URL cũ đang có người truy cập, đặt điều hướng `301/302` sang `/cong-cu` hoặc kênh `@affconsole` (không làm gãy link đã rải).
   - `[3]` **Tắt cron/job tiêu tài nguyên:** Vô hiệu hóa job tương ứng trong `scheduler.py` để thu hồi RAM/CPU/proxy ngay lập tức.
   - `[4]` **Cập nhật sổ kiểm toán:** Ghi rõ ngày cắt, lý do số liệu và bằng chứng vào `docs/keep_kill_pivot_audit.md` để thành viên mới không xây lại thứ đã chết.
   - `[5]` **Lưu trữ mã nguồn:** Giữ mã nguồn sạch trong lịch sử Git (không xóa dữ liệu lịch sử nếu đang làm bằng chứng đối chiếu `price_intervals`).

---

### SOP-03: Quy trình Nghiên cứu Thị trường Độc lập & Kiểm định Giả định (`External Evidence & Unit Economics Refresh`)

**Mục tiêu:** Đảm bảo dữ liệu chiến lược không bị "lỗi thời âm thầm" (như mốc `442T` vs `411.7T`, `Cashbag` về `0`, hay quên cập nhật thuế Shopee `01/10/2026`).

1. **Nguyên tắc Truy xuất Nguồn Độc lập:**
   - Ưu tiên theo thứ tự: **(1)** Văn bản luật / Thông tư / Help Center chính thức của sàn & cơ quan nhà nước → **(2)** Báo cáo nghiên cứu sơ cấp (`YouNet ECI`, `Cimigo`, `Ahrefs`, `ChartMogul`) → **(3)** Scrape trực tiếp trang chủ/bảng giá sống của đối thủ → **(4)** Tin tức phân tích thứ cấp (chỉ dùng tham khảo, phải kiểm chứng chéo).
   - **Cấm tuyệt đối** sao chép lại con số từ tài liệu nội bộ cũ mà không kiểm tra nguồn gốc.
2. **Xử lý Xung đột Dữ liệu (`Contradiction Protocol`):**
   - Khi nguồn mới mâu thuẫn với tài liệu repo (như `Cashbag.vn` trả `200 OK` với bộ đếm khác `0`, hoặc `Metric.vn` bỏ gói `Small/Standard` từ `08/2024`), R2 **bắt buộc phải ghi nhãn `CONTRADICTED` hoặc `UPDATED`** vào Mục 5 của `research/external_market_dossier_2026.md` kèm URL truy xuất và ngày kiểm chứng, tuyệt đối không im lặng ghi đè.
3. **Hiệu chỉnh Mô hình Đơn vị Kinh tế (`Calibration Loop`):**
   - Cuối mỗi tháng, R3 đối chiếu bảng giả định trong `affiliate_economics.py` & `dealtruth_vn_3tier_business_strategy.md` với số liệu thực từ `affiliate_clicks` và báo cáo đối soát AccessTrade/Shopee/B2B trong `task8_kpi_gate_tracker.csv`. Nếu sai lệch thực tế vượt quá **`±20%`** trong 2 chu kỳ liên tiếp, R3 phải phát hành lại bảng Bear/Base/Bull mới.

---

### SOP-04: Chu kỳ Rà soát Chiến lược Định kỳ (`Operating Cadence`)

| Chu kỳ | Cuộc họp / Nghi thức | Thành phần | Thời lượng | Đầu vào bắt buộc | Đầu ra & Quyết định |
|---|---|---|---|---|---|
| **Hàng tuần** *(Thứ 2, 09:00)* | **Weekly Ops & Traction Sync** | R1, R3, R4 (+ Eng nếu có P0) | `15 phút` | `task8_kpi_gate_tracker.csv`, `task7_b2b_crm_tracker.csv`, log `drift_detector.py` | Chốt hành động 7 ngày: kênh nào kéo click, danh sách 10 khách B2B tiếp theo, lỗi P0 cần vá. |
| **2 tuần/lần** *(Thứ 6 tuần chẵn)* | **Bi-Weekly Tactical & Branch Audit** | R1, R4, R5, Eng Lead | `45 phút` | `git status`/`diff` các nhánh đang mở, số lượng ticket SOP-01, tỷ lệ `Pending EPC` D14 | Kiểm tra kỷ luật đóng băng nhánh (`SOP-02`), điều chỉnh rổ SKU (vd: xoay từ flagship đứng giá sang phụ kiện Xtra). |
| **Hàng tháng** *(Ngày 05 hàng tháng)* | **Monthly Unit Economics & Market Refresh** | Đầy đủ R1–R5 | `90 phút` | Đối chiếu thu chi thật, `COGS` VPS/Proxy/LLM, rà quét đối thủ & chính sách sàn (`SOP-03`) | Cập nhật bảng Unit Economics thực tế vs mô hình, rà soát tuân thủ thuế/pháp lý 2026, quyết định giữ/tắt module lỗ. |
| **Hàng quý / Đạt mốc Stage-Gate** | **Stage-Gate Review (`T1 → T2 → T3`)** | Đầy đủ R1–R5 + Eng Lead | `120 phút` | Tổng kết 45–90 ngày: `Approved / Pending`, Retention B2B, `span_days` & `drift` DB | Ký biên bản **`GO` / `HOLD` / `PIVOT` / `KILL`** cho việc mở khóa tầng tiếp theo và ngân sách lập trình. |

---

## 4. Bộ Biểu Mẫu Tái Sử Dụng (`Reusable Templates`)

### Template A: Phiếu Đề Xuất Sáng Kiến / Tính Năng Mới (`Feature Proposal One-Pager`)

```markdown
# ĐỀ XUẤT SÁNG KIẾN: [Tên sáng kiến] — [Mã SOP01-YYYY-MM-XX]
- **Người đề xuất:** [Tên / Vai trò] | **Ngày:** [YYYY-MM-DD]
- **Thuộc Tầng:** [Tầng 1 / Tầng 2 / Tầng 3] | **Nhánh Git dự kiến:** [Chưa mở / Tên nhánh]

## 1. Khách hàng Trả tiền (ICP) & Nỗi đau Cụ thể
- **Ai trả tiền?** [Mô tả cụ thể phân khúc]
- **Bằng chứng thị trường bên ngoài:** [Trích >= 2 mã EXT-XX kèm URL & số liệu]

## 2. Quyền Thương mại & Tuân thủ Pháp lý 2026
- **Chiến dịch / Kênh phân phối đã được duyệt sẵn?** [Có/Chưa — nếu chưa, nêu phương án thay thế cụ thể]
- **Kiểm tra Hard-Ban List:** [Xác nhận KHÔNG vi phạm mục 1–8 của Master Hard-Ban List]
- **Kiểm tra Pháp lý 2026 (`122/2025`, `91/2025`, `75/2025`, NHNN):** [Không lưu PII / Có dấu thời gian chứng minh / Đúng quy định thuế]

## 3. Đơn vị Kinh tế Dự kiến (Base)
- **ARPA / Net EPC kỳ vọng:** `<Số tiền VND>` đ | **COGS biến đổi:** `<Số tiền VND>` đ | **Gross Margin:** `<Tỷ lệ %>` %
- **CAC ước tính:** `<Số tiền VND>` đ | **Payback:** `<Số tháng>` tháng | **LTV:CAC:** `<Hệ số>`x

## 4. Kế hoạch Kiểm chứng Thủ công 0-Code (Bắt buộc trước khi viết code)
- **Cách bán/thử bằng tài sản có sẵn (`exports/phase_b/`):** `<Mô tả kênh phân phối và mẫu thử thủ công>`
- **Ngưỡng đạt để mở khóa lập trình (Go Gate):** [VD: Tầng 2 >= 3 khách Brand/Agency (>= 699k/tháng) hoặc >= 2.0M đ/tháng MRR qua 2 tháng liên tiếp / Tầng 1 >= 400đ EPC trên >= 200–300 click]
- **Ước lượng giờ công kỹ thuật nếu qua Gate:** `<Số giờ>` giờ | **Ngân sách hạ tầng phát sinh:** `<Số tiền VND>` đ/tháng
```

---

### Template B: Bảng Chấm Điểm Cổng Chống "Sản Phẩm Rác" (`Anti-Waste Gate Scorecard` — R5 Chấm Độc Lập)

*Quy tắc chấm: Tổng điểm tối đa `100`. Đạt chuẩn khi **Tổng điểm `>= 75`** VÀ **không dính bất kỳ Điều kiện Liệt (Knock-out) nào**.*

| Tiêu chí thẩm định | Trọng số | Điều kiện Liệt (`0 điểm` = Dừng ngay) | Thang chấm điểm (0–100 quy đổi) | Điểm đạt |
|---|---:|---|---|---:|
| **1. Bằng chứng Nhu cầu Ngoài (`EXT`) & Kiểm thử 0-Code** | `30%` | Chưa có bằng chứng `[EXT-XX]` hoặc chưa chạy thử thủ công (`0` khách/click thật) | `30`: Đã có khách trả tiền/EPC đạt Gate; `15`: Có bằng chứng `[EXT]` rõ + sắp chạy thử; `0`: Suy đoán nội bộ | `[ /30]` |
| **2. Quyền Thương mại & Phương án Thay thế Thực tế** | `20%` | Phụ thuộc chiến dịch chưa duyệt (`Shopee/Tiki/Lazada CPS`, Bank trực tiếp) mà không có đường thay thế | `20`: Đã duyệt sẵn (`cellphones_cps`, `OPP_05`, B2B chuyển khoản); `10`: Có lộ trình mở khóa 1–5 ngày đã xác thực; `0`: Chờ may rủi | `[ /20]` |
| **3. Sức khỏe Đơn vị Kinh tế (`GM%`, `LTV:CAC`, `Payback`)** | `25%` | Biên gộp `< 50%`, `LTV:CAC < 2.0x`, hoặc dùng Playwright/Ads âm ROI | `25`: `GM >= 75%`, `LTV:CAC >= 3x`, `Payback <= 6m`; `15`: Đạt mức sàn `2.5x`; `0`: Lỗ/âm biên | `[ /25]` |
| **4. Tuân thủ Pháp lý 2026 & Hard-Ban List** | `15%` | Chạm Hard-Ban List hoặc lưu PII người mua trái Luật `91/2025` / thiếu chứng cứ Luật `75/2025` | `15`: Data-plane `0%` shopper PII (`minimal-B2B-contact-PII` có đồng ý `/chinh-sach`), chuẩn thuế/HĐĐT & Luật 2026; `0`: Có rủi ro pháp lý/CWS | `[ /15]` |
| **5. Độ gọn Kỹ thuật & Tận dụng Tài sản Sẵn có** | `10%` | Mở nhánh UI/CSS mới >200 LOC hoặc xây DB/infra phức tạp trước khi cần | `10`: Tái sử dụng `>= 80%` code sẵn / không cần code mới; `5`: Sửa tối thiểu có test; `0`: Over-engineering | `[ /10]` |
| **TỔNG ĐIỂM & PHÁN QUYẾT** | **`100%`** | **Phải = `0` điều kiện liệt** | **`>= 75`: DUYỆT (`GO`) \| `50–74`: TRẢ VỀ CHỈNH (`HOLD`) \| `< 50`: TỪ CHỐI (`KILL`)** | **`[ /100]`** |

---

### Template C: Checklist Rà Soát Định Kỳ Hàng Tháng & Chuyển Tầng (`Stage-Gate Review Checklist`)

- `[ ]` **1. Vệ sinh P0 & Đo lường:** 100% link phát sinh traffic đi qua `/go/{click_code}`, `0` voucher `0đ` chưa duyệt xuất hiện trên CTA công khai, `0` lỗi rò rỉ route quản trị hay dữ liệu giả `?sim=1`.
- `[ ]` **2. Độ tươi Dữ liệu Thật:** Worker chạy 24/7 trên VPS VN (`AZDIGI`), tỷ lệ lỗi parser `drift_detector.py < 5%`, kiểm tra `span_days` thực tế của `price_intervals`.
- `[ ]` **3. Sổ Thực thu vs. Giả định:** Đối chiếu `Pending EPC_adj`, `Approved / Pending` (chuẩn `>= 65–70%`), `Churn B2B` (chuẩn `<= 5%/tháng`), `MRR` thực thu (đạt `>= 2.0M/tháng` qua 2 chu kỳ trước khi code multi-tenant?), nghĩa vụ xuất **hóa đơn điện tử B2B** (`HKD`/`TNHH`), và `Gross Margin %` thực tế sau chi phí VPS + proxy + thuế `10%`.
- `[ ]` **4. Kiểm toán Nhánh Git & Anti-Waste:** Chạy `git status -s` xác nhận không có nhánh UI/CSS phình to vô chủ; kiểm tra mọi PR tháng qua đều có mã `SOP01-Gate-ID`.
- `[ ]` **5. Cập nhật Bằng chứng Ngoài & Pháp lý:** Có thay đổi nào mới từ Shopee/TikTok/AccessTrade/Luật `122/2025`, `91/2025`, `75/2025` cần cập nhật vào `research/external_market_dossier_2026.md`?
- `[ ]` **6. Chốt Quyết định Cổng (`GO` / `HOLD` / `PIVOT` / `KILL`):** Ghi nhận rõ chỉ số đạt/trượt so với ngưỡng định lượng của Tầng hiện tại trước khi mở khóa Tầng kế tiếp.
