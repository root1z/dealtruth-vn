"""Rewrite raw Phase B affiliate links (shorten.asia / go.isclix.com) to tracked /go/{click_code} URLs."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

_TEMP_HOSTS = ("trycloudflare.com", "localhost", "127.0.0.1", "0.0.0.0", "::1")
_RAW_AFF_URL_RE = re.compile(r"https?://(?:shorten\.asia|go\.isclix\.com)[^\s)>\"]+")


def validate_public_base_url(public_base_url: str) -> str:
    """Validate fixed public domain URL, rejecting blank, local, or trycloudflare hosts."""
    clean = (public_base_url or "").strip().rstrip("/")
    if not clean:
        raise ValueError("PUBLIC_BASE_URL must not be blank.")

    parsed = urlparse(clean)
    if parsed.scheme not in ("http", "https") or not parsed.netloc or not parsed.hostname:
        raise ValueError(f"PUBLIC_BASE_URL must start with http:// or https://: {public_base_url!r}")

    host = parsed.hostname.lower().rstrip(".")
    if any(tmp in host for tmp in _TEMP_HOSTS) or any(tmp in clean.lower() for tmp in _TEMP_HOSTS):
        raise ValueError(
            f"Refusing temporary or local PUBLIC_BASE_URL ({public_base_url!r}); configure a fixed domain."
        )
    return clean


def _collect_nested_offers(node: object, link_map: dict[str, str]) -> None:
    if isinstance(node, dict):
        offers = node.get("offers")
        if isinstance(offers, list):
            for offer in offers:
                if not isinstance(offer, dict):
                    continue
                aff_url = str(offer.get("affiliate_url") or "").strip()
                click_code = str(offer.get("click_code") or "").strip()
                go_path = str(offer.get("tracked_go_path") or (f"/go/{click_code}" if click_code else "")).strip()
                if aff_url and go_path:
                    link_map[aff_url] = go_path if go_path.startswith("/") else f"/{go_path}"
        for key, val in node.items():
            if key != "offers":
                _collect_nested_offers(val, link_map)
    elif isinstance(node, list):
        for item in node:
            _collect_nested_offers(item, link_map)


def build_link_map_from_export(data: dict) -> dict[str, str]:
    """Build {raw_affiliate_url: '/go/<click_code>'} mapping from exp_tg_tech_d14_links.json."""
    link_map: dict[str, str] = {}

    for item in data.get("cellphones_deals") or []:
        if not isinstance(item, dict):
            continue
        click_code = str(item.get("click_code") or "").strip()
        if not click_code:
            continue
        go_path = f"/go/{click_code}"
        for field in ("best_buy_link", "short_link", "affiliate_url"):
            raw_url = str(item.get(field) or "").strip()
            if raw_url:
                link_map[raw_url] = go_path

    for item in data.get("opp05_offers") or []:
        if not isinstance(item, dict):
            continue
        aff_url = str(item.get("affiliate_url") or "").strip()
        click_code = str(item.get("click_code") or "").strip()
        go_path = str(item.get("tracked_go_path") or (f"/go/{click_code}" if click_code else "")).strip()
        if aff_url and go_path:
            link_map[aff_url] = go_path if go_path.startswith("/") else f"/{go_path}"

    _collect_nested_offers(data, link_map)
    return link_map


def rewrite_deal_pack_links(
    markdown_text: str,
    link_map: dict[str, str],
    public_base_url: str,
) -> tuple[str, int]:
    """Replace raw AccessTrade links with '{public_base_url}/go/{click_code}'."""
    clean_base = validate_public_base_url(public_base_url)
    if not link_map:
        return markdown_text, 0

    normalized_map = {
        raw: f"{clean_base}{go_path if go_path.startswith('/') else f'/{go_path}'}"
        for raw, go_path in link_map.items()
        if raw
    }
    if not normalized_map:
        return markdown_text, 0

    ordered_keys = sorted(normalized_map.keys(), key=len, reverse=True)
    pattern = re.compile("|".join(re.escape(k) for k in ordered_keys))

    replaced = 0

    def _sub(match: re.Match[str]) -> str:
        nonlocal replaced
        replaced += 1
        return normalized_map[match.group(0)]

    rendered = pattern.sub(_sub, markdown_text)
    return rendered, replaced


def _default_repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    repo_root = _default_repo_root()
    parser = argparse.ArgumentParser(
        description="Rewrite Phase B Telegram pack shorten.asia / go.isclix.com links to {PUBLIC_BASE_URL}/go/{click_code}."
    )
    parser.add_argument(
        "--base-url",
        default=os.environ.get("PUBLIC_BASE_URL", ""),
        help="Fixed HTTPS domain (e.g. https://dealtruth.vn). Defaults to PUBLIC_BASE_URL env.",
    )
    parser.add_argument(
        "--input",
        default=str(repo_root / "exports" / "phase_b" / "task6a_telegram_deal_pack.md"),
        help="Path to input markdown deal pack.",
    )
    parser.add_argument(
        "--links-json",
        default=str(repo_root / "exports" / "phase_b" / "exp_tg_tech_d14_links.json"),
        help="Path to exported link metadata JSON.",
    )
    parser.add_argument(
        "--output",
        default=str(repo_root / "exports" / "phase_b" / "task6a_telegram_deal_pack_tracked.md"),
        help="Output markdown path (ignored when --in-place or --dry-run is set).",
    )
    parser.add_argument(
        "--in-place",
        action="store_true",
        help="Overwrite --input in place.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and print replacement summary without writing to disk.",
    )
    args = parser.parse_args(argv)

    try:
        clean_base = validate_public_base_url(args.base_url)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    input_path = Path(args.input)
    links_path = Path(args.links_json)
    output_path = input_path if args.in_place else Path(args.output)

    raw_md = input_path.read_text(encoding="utf-8")
    export_data = json.loads(links_path.read_text(encoding="utf-8"))
    link_map = build_link_map_from_export(export_data)
    rendered, replaced = rewrite_deal_pack_links(raw_md, link_map, clean_base)
    remaining = len(_RAW_AFF_URL_RE.findall(rendered))

    mode_label = "DRY-RUN" if args.dry_run else "WRITTEN"
    print(
        f"[{mode_label}] base_url={clean_base} replaced={replaced} remaining_raw={remaining} target={output_path}"
    )

    if not args.dry_run:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(rendered, encoding="utf-8")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
