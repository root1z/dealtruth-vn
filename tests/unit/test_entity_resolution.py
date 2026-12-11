"""Unit tests for cross-platform canonical SKU entity resolution and hard vetoes."""

from sqlalchemy.dialects import postgresql

from dealtruth.platform.entity_resolution import (
    _build_pg_blocking_stmt,
    extract_product_signature,
    score_canonical_match,
)


def test_hard_veto_blocks_pro_storage_gen_and_accessory_false_merges() -> None:
    ip16_128 = extract_product_signature("iPhone 16 128GB Chính hãng VN/A", [], "tech_appliance", 21_990_000)
    ip16_pro_128 = extract_product_signature(
        "iPhone 16 Pro 128GB Chính hãng VN/A", [], "tech_appliance", 28_490_000
    )
    ip16_256 = extract_product_signature("iPhone 16 256GB Chính hãng VN/A", [], "tech_appliance", 24_990_000)
    case_ip16 = extract_product_signature("Ốp lưng MagSafe iPhone 16 Pro 128GB", [], "tech_appliance", 490_000)
    xm4 = extract_product_signature("Tai nghe Sony WH-1000XM4 Chính hãng", [], "tech_appliance", 4_990_000)
    xm5 = extract_product_signature("Tai nghe Sony WH-1000XM5 Chính hãng", [], "tech_appliance", 5_990_000)
    xm5_fpt = extract_product_signature(
        "Tai nghe Bluetooth choàng đầu Sony WH-1000XM5", [], "tech_appliance", 6_490_000
    )

    for a, b, expected_veto in (
        (ip16_128, ip16_pro_128, "TIER_MISMATCH"),
        (ip16_128, ip16_256, "STORAGE_MISMATCH"),
        (case_ip16, ip16_pro_128, "ACCESSORY_MISMATCH"),
        (xm4, xm5, "GENERATION_MISMATCH"),
    ):
        res = score_canonical_match(a, b)
        assert res.match_score == 0.0 and res.decision == "rejected" and res.veto_reason == expected_veto

    same = score_canonical_match(xm5, xm5_fpt)
    assert same.veto_reason is None and same.match_score >= 0.90 and same.decision == "auto_approved"


def test_remaining_hard_vetoes_brand_ram_pack_volume_and_price_ratio() -> None:
    # BRAND_MISMATCH
    samsung_s24 = extract_product_signature("Samsung Galaxy S24 256GB", [], "tech_appliance", 18_990_000)
    xiaomi_14 = extract_product_signature("Xiaomi 14 256GB", [], "tech_appliance", 18_990_000)
    brand_res = score_canonical_match(samsung_s24, xiaomi_14)
    assert brand_res.match_score == 0.0
    assert brand_res.decision == "rejected"
    assert brand_res.veto_reason == "BRAND_MISMATCH"

    # RAM_MISMATCH (same storage 512GB, different RAM 8GB vs 16GB)
    mac_8 = extract_product_signature("Laptop Apple MacBook Air M3 8GB 512GB", [], "tech_appliance", 29_990_000)
    mac_16 = extract_product_signature(
        "Laptop Apple MacBook Air M3 16GB 512GB", [], "tech_appliance", 33_990_000
    )
    assert mac_8.is_accessory is False  # 'laptop' must not match 'op '
    assert mac_16.is_accessory is False
    ram_res = score_canonical_match(mac_8, mac_16)
    assert ram_res.match_score == 0.0
    assert ram_res.decision == "rejected"
    assert ram_res.veto_reason == "RAM_MISMATCH"

    # PACK_VOLUME_MISMATCH: pack quantity mismatch & >5% volume mismatch
    milk_single = extract_product_signature("Sữa tươi TH True Milk 180ml", [], "cosmetics_fmcg", 10_000)
    milk_pack48 = extract_product_signature(
        "Thùng 48 hộp sữa tươi TH True Milk 180ml", [], "cosmetics_fmcg", 420_000
    )
    pack_res = score_canonical_match(milk_single, milk_pack48)
    assert pack_res.match_score == 0.0
    assert pack_res.decision == "rejected"
    assert pack_res.veto_reason == "PACK_VOLUME_MISMATCH"

    serum_30 = extract_product_signature(
        "Serum La Roche-Posay Hyalu B5 30ml", [], "cosmetics_fmcg", 950_000
    )
    serum_50 = extract_product_signature(
        "Serum La Roche-Posay Hyalu B5 50ml", [], "cosmetics_fmcg", 1_350_000
    )
    vol_res = score_canonical_match(serum_30, serum_50)
    assert vol_res.match_score == 0.0
    assert vol_res.decision == "rejected"
    assert vol_res.veto_reason == "PACK_VOLUME_MISMATCH"

    # <= 5% volume tolerance is NOT vetoed
    serum_31 = extract_product_signature(
        "Serum La Roche-Posay Hyalu B5 31ml", [], "cosmetics_fmcg", 960_000
    )
    vol_ok = score_canonical_match(serum_30, serum_31)
    assert vol_ok.veto_reason != "PACK_VOLUME_MISMATCH"

    # PRICE_RATIO_OUTLIER (> 2.2x or < 0.45x)
    s24_normal = extract_product_signature("Samsung Galaxy S24 256GB", [], "tech_appliance", 18_000_000)
    s24_extreme_low = extract_product_signature(
        "Samsung Galaxy S24 256GB", [], "tech_appliance", 7_000_000
    )
    s24_extreme_high = extract_product_signature(
        "Samsung Galaxy S24 256GB", [], "tech_appliance", 45_000_000
    )
    for outlier in (s24_extreme_low, s24_extreme_high):
        price_res = score_canonical_match(outlier, s24_normal)
        assert price_res.match_score == 0.0
        assert price_res.decision == "rejected"
        assert price_res.veto_reason == "PRICE_RATIO_OUTLIER"


def test_gtin_mpn_match_and_signature_extraction_details() -> None:
    sig_1tb = extract_product_signature(
        "Điện thoại iPhone 16 Pro Max 1TB Chính hãng VN/A",
        [{"label": "Thương hiệu", "value": "Apple"}, {"label": "GTIN", "value": "195949789012"}],
        "tech_appliance",
        38_990_000,
    )
    assert sig_1tb.brand == "apple"
    assert sig_1tb.storage_gb == 1024
    assert sig_1tb.tier_modifiers == frozenset({"pro", "max"})
    assert sig_1tb.generation_num == "16"
    assert sig_1tb.gtin_mpn == "195949789012"
    assert sig_1tb.is_accessory is False

    sig_alt = extract_product_signature(
        "Apple iPhone 16 Pro Max 1TB Bản Quốc Tế",
        [{"label": "EAN", "value": "195949789012"}],
        "tech_appliance",
        39_490_000,
    )
    res = score_canonical_match(sig_1tb, sig_alt)
    assert res.veto_reason is None
    assert res.match_score == 0.99
    assert res.decision == "auto_approved"


def test_borderline_score_and_distinct_models_rejected() -> None:
    canon = extract_product_signature("Tai nghe Sony WH-1000XM5", [], "tech_appliance", 5_990_000)
    borderline = extract_product_signature(
        "Tai nghe Sony WH-1000XM5 Màu Đen Bạc", [], "tech_appliance", 6_190_000
    )
    border_res = score_canonical_match(borderline, canon)
    assert border_res.veto_reason is None
    assert 0.72 <= border_res.match_score < 0.90
    assert border_res.decision == "pending_review"

    speaker = extract_product_signature("Loa Sony SRS-XB13", [], "tech_appliance", 1_190_000)
    speaker_no_price = speaker.model_copy(update={"price_vnd": None})
    canon_no_price = canon.model_copy(update={"price_vnd": None})
    diff_res = score_canonical_match(speaker_no_price, canon_no_price)
    assert diff_res.veto_reason is None
    assert diff_res.match_score < 0.72
    assert diff_res.decision == "rejected"


def test_real_vn_tech_variants_and_pg_trigram_query_compile() -> None:
    s24_plus = extract_product_signature("Samsung Galaxy S24+ 256GB", [], "tech_appliance", 22_990_000)
    s24_plus_alt = extract_product_signature(
        "Điện thoại Samsung Galaxy S24 Plus 256GB Chính hãng", [], "tech_appliance", 23_490_000
    )
    res_s24 = score_canonical_match(s24_plus, s24_plus_alt)
    assert res_s24.veto_reason is None
    assert res_s24.match_score >= 0.90
    assert res_s24.decision == "auto_approved"

    ap4 = extract_product_signature("Tai nghe Apple AirPods 4", [], "tech_appliance", 3_490_000)
    ap4_anc = extract_product_signature(
        "Apple AirPods 4 Chống Ồn Chủ Động (ANC)", [], "tech_appliance", 4_790_000
    )
    res_ap4 = score_canonical_match(ap4, ap4_anc)
    assert res_ap4.match_score == 0.0
    assert res_ap4.veto_reason == "TIER_MISMATCH"

    mac13 = extract_product_signature(
        "Laptop Apple MacBook Air 13 inch M3 8GB 256GB", [], "tech_appliance", 27_990_000
    )
    assert mac13.generation_num == "m3"
    assert mac13.ram_gb == 8 and mac13.storage_gb == 256

    sql_str = str(
        _build_pg_blocking_stmt(s24_plus, "tech_appliance").compile(dialect=postgresql.dialect())
    )
    assert "similarity(canonical_products.normalized_name" in sql_str
    assert "LIMIT" in sql_str


def test_brand_extraction_prefers_specs_and_earliest_alias() -> None:
    anker_compat = extract_product_signature(
        "Pin sạc dự phòng Anker 20000mAh cho Samsung / iPhone",
        [],
        "tech_appliance",
        650_000,
    )
    assert anker_compat.brand == "anker"

    spec_wins = extract_product_signature(
        "Pin sạc dự phòng Anker 20000mAh cho Samsung / iPhone",
        [{"label": "Thương hiệu", "value": "Baseus"}],
        "tech_appliance",
        650_000,
    )
    assert spec_wins.brand == "baseus"


def test_model_extraction_chip_order_intermediate_line_and_prefixed_units() -> None:
    mac_chip_first = extract_product_signature(
        "MacBook Air M3 13.6 inch 8GB 256GB", [], "tech_appliance", 27_990_000
    )
    mac_size_first = extract_product_signature(
        "MacBook Air 13 inch M3 8GB 256GB", [], "tech_appliance", 27_490_000
    )
    assert mac_chip_first.model_code == "MACBOOK-M3"
    assert mac_size_first.model_code == "MACBOOK-M3"
    assert mac_chip_first.generation_num == "m3"
    assert mac_size_first.generation_num == "m3"

    emb_num = extract_product_signature("Loa Marshall Emberton 2", [], "tech_appliance", 3_990_000)
    emb_rom = extract_product_signature("Loa Marshall Emberton II", [], "tech_appliance", 4_190_000)
    stan_num = extract_product_signature("Loa Marshall Stanmore 2", [], "tech_appliance", 6_990_000)
    assert emb_num.model_code == "EMBERTON-2" and emb_num.generation_num == "2"
    assert emb_rom.model_code == "EMBERTON-2" and emb_rom.generation_num == "2"
    assert stan_num.model_code == "STANMORE-2" and stan_num.generation_num == "2"

    emb_match = score_canonical_match(emb_num, emb_rom)
    assert emb_match.veto_reason is None
    assert emb_match.match_score >= 0.90
    assert emb_match.decision == "auto_approved"

    emb_vs_stan = score_canonical_match(emb_num, stan_num)
    assert emb_vs_stan.decision == "rejected"

    anessa = extract_product_signature(
        "Kem chống nắng Anessa SPF50 60ml", [], "cosmetics_fmcg", 450_000
    )
    anker_pd = extract_product_signature(
        "Pin sạc dự phòng Anker PD20W A1689", [], "tech_appliance", 690_000
    )
    assert anessa.model_code != "SPF50"
    assert anker_pd.model_code == "A1689"


def test_pg_blocking_brand_filter_includes_aliases_and_empty_brands() -> None:
    loreal_sig = extract_product_signature(
        "Nước tẩy trang L'Oréal Micellar Water 400ml", [], "cosmetics_fmcg", 180_000
    )
    compiled = _build_pg_blocking_stmt(loreal_sig, "cosmetics_fmcg").compile(
        dialect=postgresql.dialect()
    )
    flat_params = {str(v) for val in compiled.params.values() for v in (val if isinstance(val, (list, tuple)) else [val])}
    assert "l'oreal" in flat_params
    assert "generic" in flat_params
    assert "unknown" in flat_params


def test_skincare_skin_titles_not_flagged_as_accessories_and_tech_skin_still_flagged() -> None:
    for title in (
        "Simple Kind To Skin Sữa rửa mặt 150ml",
        "Kem chống nắng Skin Aqua Tone Up UV 50g",
        "Paula's Choice Skin Perfecting 2% BHA 118ml",
    ):
        sig_fmcg = extract_product_signature(title, [], "cosmetics_fmcg", 250_000)
        sig_tech = extract_product_signature(title, [], "tech_appliance", 250_000)
        assert sig_fmcg.is_accessory is False
        assert sig_tech.is_accessory is False

    for acc_title in ("Skin dán MacBook Air M3", "Skin iPhone 16 Pro"):
        acc_sig = extract_product_signature(acc_title, [], "tech_appliance", 150_000)
        assert acc_sig.is_accessory is True


def test_percentage_strength_and_multiword_brand_model_extraction() -> None:
    pc_full = extract_product_signature(
        "Paula's Choice Skin Perfecting 2% BHA 118ml", [], "cosmetics_fmcg", 250_000
    )
    assert pc_full.brand == "paula's choice"
    assert pc_full.generation_num is None
    assert pc_full.model_code == "SKIN-PERFECTING-BHA"

    pc_short = extract_product_signature(
        "Paula's Choice 2% BHA 118ml", [], "cosmetics_fmcg", 250_000
    )
    assert pc_short.generation_num is None
    assert pc_short.model_code == "BHA"

    lrp = extract_product_signature(
        "Serum La Roche-Posay Hyalu B5 30ml", [], "cosmetics_fmcg", 850_000
    )
    assert lrp.brand == "la roche-posay"
    assert "LA" not in lrp.model_code.split("-")
    assert "ROCHE" not in lrp.model_code.split("-")
