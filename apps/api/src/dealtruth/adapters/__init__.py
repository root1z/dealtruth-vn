"""Platform adapters for Tiki, VN retail chains, and cold-start backfill."""

from dealtruth.adapters.backfill import parse_backfill_records
from dealtruth.adapters.base import AdapterFetchResult, AdapterSkuPayload, FetchStatus
from dealtruth.adapters.retail_vn import fetch_retail_product, parse_retail_html
from dealtruth.adapters.tiki import fetch_tiki_product, parse_tiki_product_json

__all__ = [
    "AdapterFetchResult",
    "AdapterSkuPayload",
    "FetchStatus",
    "fetch_retail_product",
    "fetch_tiki_product",
    "parse_backfill_records",
    "parse_retail_html",
    "parse_tiki_product_json",
]
