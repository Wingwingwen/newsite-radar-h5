#!/usr/bin/env python3
"""
New Site Radar -> Filter & Probe Pricing -> LLM Brief & Chinese Review -> Static H5 JSON + iOS Bark Push
Zero external dependencies (Python 3.9+ stdlib only).
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import difflib
import html as html_lib
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.json"
DATA_DIR = ROOT / "docs" / "data"
HISTORY_DIR = DATA_DIR / "history"
SEEN_PATH = DATA_DIR / "seen_domains.json"

USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

CATEGORY_LABELS = {
    "ai_tool": "AI 工具",
    "saas": "SaaS",
    "devtool": "开发工具",
    "utility_tool": "实用工具",
    "ecommerce": "电商",
    "agency_service": "代理/服务",
    "finance_crypto": "金融/加密",
    "education": "教育",
    "community_directory": "社区/导航",
    "media_news": "媒体资讯",
    "blog_portfolio": "博客/作品集",
    "gaming_entertainment": "游戏娱乐",
    "health_lifestyle": "健康生活",
    "local_business": "本地商家",
}

AUDIENCE_LABELS = {
    "b2b": "B2B",
    "developer": "开发者",
    "creator_prosumer": "创作者",
    "b2c": "B2C",
}

MONETIZATION_LABELS = {
    "subscription_saas": "订阅制",
    "usage_credits": "点数/按量",
    "one_time_digital": "买断制",
    "ecommerce_goods": "实物电商",
    "service_leadgen": "获客/服务",
    "free_ad_none": "免费",
}

PAYMENT_LABELS = {
    "stripe": "Stripe",
    "lemon_squeezy": "Lemon Squeezy",
    "paddle": "Paddle",
    "shopify": "Shopify",
    "gumroad": "Gumroad",
    "creem": "Creem",
    "polar": "Polar",
}

SOURCE_LABELS = {
    "newest_quality": "首页高质量",
    "one_time_digital": "一次性付款",
    "utility_tool": "Web 实用工具",
    "top_quality": "高分精选",
}

GRADE_RANK = {"S": 4, "A": 3, "B": 2, "C": 1, "": 0}


def http_get(url: str, timeout: int = 20, retries: int = 2) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            if exc.code == 429 and attempt < retries:
                wait_s = 5 * (attempt + 1)
                print(f"[warn] 429 on {url}, waiting {wait_s}s before retry...", file=sys.stderr)
                time.sleep(wait_s)
                continue
            raise
    return ""


def http_post_json(
    url: str,
    payload: Dict[str, Any],
    headers: Optional[Dict[str, str]] = None,
    timeout: int = 60,
) -> Dict[str, Any]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req_headers = {
        "Content-Type": "application/json; charset=utf-8",
        "User-Agent": USER_AGENT,
    }
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {"raw": raw}


def fetch_sites_from_url(base_url: str, source_name: str, pages: int = 1) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for page in range(1, pages + 1):
        url = base_url if page == 1 else f"{base_url}{'&' if '?' in base_url else '?'}page={page}"
        try:
            page_html = http_get(url)
        except Exception as exc:
            print(f"[warn] Failed to fetch {url}: {exc}", file=sys.stderr)
            break

        m = re.search(r'<script[^>]+id="site-data"[^>]*>(.*?)</script>', page_html, re.S)
        if not m:
            print(f"[warn] No #site-data JSON found in {url}", file=sys.stderr)
            break
        try:
            batch = json.loads(m.group(1))
            if not batch:
                break
            for row in batch:
                row["_source"] = source_name
            items.extend(batch)
        except json.JSONDecodeError as exc:
            print(f"[warn] Failed to parse #site-data in {url}: {exc}", file=sys.stderr)
            break

        if page < pages:
            time.sleep(2.0)
    return items


def fetch_rising_niches(url: str, limit: int = 12) -> List[Dict[str, Any]]:
    try:
        page_html = http_get(url)
    except Exception as exc:
        print(f"[warn] Failed to fetch rising niches: {exc}", file=sys.stderr)
        return []

    pattern = re.compile(
        r'<a class="niche card" href="([^"]+)"[^>]*>.*?'
        r'<span class="rank num"[^>]*>(\d+)</span>.*?'
        r'<span class="kw"[^>]*>([^<]+)</span>.*?'
        r'<span class="count num" title="([^"]*)"[^>]*>([^<]+)<span class="delta"[^>]*>([^<]+)</span>',
        re.S,
    )
    results = []
    for m in pattern.finditer(page_html):
        href, rank, kw, title_attr, count_str, delta = m.groups()
        results.append(
            {
                "rank": int(rank),
                "keyword": html_lib.unescape(kw).strip(),
                "count": html_lib.unescape(count_str).strip(),
                "delta": html_lib.unescape(delta).strip(),
                "detail": html_lib.unescape(title_attr).strip(),
                "url": f"https://newsiteradar.app{href}" if href.startswith("/") else href,
            }
        )
        if len(results) >= limit:
            break
    return results


def load_seen_domains(keep_days: int) -> Dict[str, str]:
    if not SEEN_PATH.exists():
        return {}
    try:
        raw = json.loads(SEEN_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}
    cutoff = (dt.date.today() - dt.timedelta(days=keep_days)).isoformat()
    return {k: v for k, v in raw.items() if isinstance(v, str) and v >= cutoff}


def save_seen_domains(seen: Dict[str, str]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SEEN_PATH.write_text(json.dumps(seen, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def normalize_domain(domain: str) -> str:
    d = (domain or "").strip().lower()
    if d.startswith("www."):
        d = d[4:]
    return d


def derive_product_name(domain: str, title: str) -> str:
    t = (title or "").strip()
    if t:
        first = re.split(r"\s*[—–|:\-·•]\s*", t)[0].strip()
        if 2 <= len(first) <= 24:
            return first
    base = normalize_domain(domain).split(".")[0]
    return base.capitalize() if base else domain


def is_similar_title(title: str, existing_titles: List[str], threshold: float) -> bool:
    t = re.sub(r"\W+", " ", (title or "").lower()).strip()
    if not t:
        return False
    for other in existing_titles:
        ratio = difflib.SequenceMatcher(None, t, other).ratio()
        if ratio >= threshold:
            return True
    return False


def score_site_rules(site: Dict[str, Any], filters: Dict[str, Any]) -> Dict[str, Any]:
    score = 0.0
    reasons: List[str] = []

    q = float(site.get("quality_score") or 0.0)
    score += min(55.0, (q / 3.0) * 55.0)
    if q >= 2.5:
        reasons.append(f"高质量 Q{q:.1f}")

    cat = site.get("category") or ""
    if cat in ("utility_tool", "saas", "ai_tool", "devtool"):
        score += 12.0

    mon = site.get("monetization") or ""
    if mon == "one_time_digital":
        score += 10.0
        reasons.append("一次性买断")
    elif mon in ("subscription_saas", "usage_credits"):
        score += 6.0

    payments = site.get("payments") or []
    if payments:
        pay_names = [PAYMENT_LABELS.get(p, p) for p in payments]
        score += 6.0
        reasons.append("已接 " + "/".join(pay_names[:2]))

    if site.get("has_pricing"):
        score += 4.0
        if not payments:
            reasons.append("含定价页")

    domain = normalize_domain(site.get("domain", ""))
    pref_tlds = filters.get("preferred_tlds") or []
    if any(domain.endswith(tld) for tld in pref_tlds):
        score += 3.0

    lang = (site.get("site_lang") or "").lower()
    pref_langs = [x.lower() for x in (filters.get("preferred_languages") or [])]
    if pref_langs and lang in pref_langs:
        score += 3.0

    text_blob = f"{site.get('title', '')} {site.get('description', '')} {domain}".lower()
    matched_kw = [kw for kw in (filters.get("boost_keywords") or []) if re.search(rf"\b{re.escape(kw.lower())}\b", text_blob)]
    if matched_kw:
        score += min(12.0, len(matched_kw) * 3.0)
        reasons.append("命中词: " + ", ".join(matched_kw[:3]))

    final_score = round(min(100.0, score), 1)
    if not reasons:
        reasons.append(f"质量分 Q{q:.1f}")

    return {
        "rule_score": final_score,
        "reasons": reasons,
        "matched_keywords": matched_kw[:5],
    }


def rule_grade(rule_score: float, q: float) -> str:
    if rule_score >= 82 or q >= 2.6:
        return "S"
    if rule_score >= 70 or q >= 2.2:
        return "A"
    return "B"


def filter_and_rank(raw_items: List[Dict[str, Any]], cfg: Dict[str, Any], seen: Dict[str, str], ignore_seen: bool = False) -> List[Dict[str, Any]]:
    filters = cfg["filters"]
    min_q = float(filters.get("min_quality", 1.6))
    req_pay_below = float(filters.get("require_payment_or_pricing_below_quality", 0))
    allowed_cats = set(filters.get("allowed_categories") or [])
    excluded_cats = set(filters.get("excluded_categories") or [])
    excluded_mon = set(filters.get("excluded_monetization") or [])
    exclude_kws = [k.lower() for k in (filters.get("exclude_keywords") or [])]
    sim_threshold = float(filters.get("title_similarity_threshold", 0.72))

    # Deduplicate raw items by root domain while collecting all source channels
    by_domain: Dict[str, Dict[str, Any]] = {}
    sources_map: Dict[str, List[str]] = {}
    for item in raw_items:
        dom = normalize_domain(item.get("domain", ""))
        if not dom:
            continue
        src = item.get("_source", "")
        if src:
            sources_map.setdefault(dom, [])
            if src not in sources_map[dom]:
                sources_map[dom].append(src)
        prev = by_domain.get(dom)
        if not prev or len(item.get("payments") or []) > len(prev.get("payments") or []):
            by_domain[dom] = item

    kept: List[Dict[str, Any]] = []
    kept_norm_titles: List[str] = []

    for dom, item in by_domain.items():
        if not ignore_seen and dom in seen:
            continue

        q = float(item.get("quality_score") or 0.0)
        if q < min_q:
            continue

        cat = item.get("category") or ""
        if excluded_cats and cat in excluded_cats:
            continue
        if allowed_cats and cat and cat not in allowed_cats:
            continue

        mon = item.get("monetization") or ""
        if excluded_mon and mon in excluded_mon:
            continue

        payments = item.get("payments") or []
        has_pricing = bool(item.get("has_pricing"))
        if req_pay_below > 0 and q < req_pay_below and not payments and not has_pricing:
            continue

        title = (item.get("title") or "").strip()
        desc = (item.get("description") or "").strip()
        blob = f"{dom} {title} {desc}".lower()
        if any(bad in blob for bad in exclude_kws):
            continue

        if is_similar_title(title, kept_norm_titles, sim_threshold):
            continue

        scored = score_site_rules(item, filters)
        kept_norm_titles.append(re.sub(r"\W+", " ", title.lower()).strip())
        srcs = sources_map.get(dom, [])

        kept.append(
            {
                "domain": dom,
                "product_name": derive_product_name(dom, title),
                "url": item.get("final_url") or f"https://{dom}",
                "pricing_url": item.get("pricing_url") if has_pricing else None,
                "has_pricing": has_pricing,
                "title": title or dom,
                "description": desc,
                "favicon": item.get("favicon") or "",
                "og_image": item.get("og_image") or "",
                "list_date": item.get("list_date") or "",
                "found_at": item.get("first_qualified_at") or "",
                "lang": (item.get("site_lang") or "").upper(),
                "quality_score": round(q, 2),
                "category": cat,
                "category_label": CATEGORY_LABELS.get(cat, cat or "未分类"),
                "audience": item.get("audience") or "",
                "audience_label": AUDIENCE_LABELS.get(item.get("audience") or "", ""),
                "monetization": mon,
                "monetization_label": MONETIZATION_LABELS.get(mon, ""),
                "payments": [PAYMENT_LABELS.get(p, p) for p in payments],
                "sources": [SOURCE_LABELS.get(s, s) for s in srcs],
                "rule_score": scored["rule_score"],
                "reasons": scored["reasons"],
                "matched_keywords": scored["matched_keywords"],
                "core_need": "",
                "pricing_text": "",
                "grade": rule_grade(scored["rule_score"], q),
                "seo_keywords": [],
                "zh_title": "",
                "zh_description": "",
                "ai_score": None,
                "ai_summary": "",
                "ai_angle": "",
                "_pricing_snippet": "",
                "_seo_hints": "",
            }
        )

    kept.sort(key=lambda x: (x["rule_score"], x["quality_score"]), reverse=True)
    return kept


def extract_price_snippet_from_html(page_html: str, max_chars: int = 420) -> str:
    # Remove scripts, styles, SVGs
    cleaned = re.sub(r"<(script|style|svg|noscript|template)[^>]*>.*?</\1>", " ", page_html, flags=re.S | re.I)
    text = html_lib.unescape(re.sub(r"<[^>]+>", " ", cleaned))
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return ""

    # Find compact windows around price symbols / pricing terms
    price_re = re.compile(
        r"(?:[$€£¥]\s?\d[\d.,]*(?:\s?(?:/\s?(?:mo|month|yr|year|seat|user|wk|week)|one-?time|lifetime|pro|starter|credits?))?|"
        r"\b\d[\d.,]*\s?(?:USD|EUR|GBP)\b)",
        re.I,
    )
    windows: List[str] = []
    used_ranges: List[Tuple[int, int]] = []
    for m in price_re.finditer(text):
        start = max(0, m.start() - 45)
        end = min(len(text), m.end() + 75)
        if any(not (end < s or start > e) for s, e in used_ranges):
            continue
        used_ranges.append((start, end))
        windows.append(text[start:end].strip())
        if sum(len(w) for w in windows) >= max_chars:
            break

    if windows:
        return " | ".join(windows)[:max_chars]

    # Secondary check for explicit free/pricing mentions
    if re.search(r"\b(free forever|100% free|completely free|open source)\b", text, re.I):
        return "Mentions free / open source on site."
    return ""


def guess_pricing_fallback(item: Dict[str, Any], snippet: str) -> str:
    if snippet:
        m = re.search(r"([$€£¥]\s?\d+(?:\.\d{1,2})?)\s*(?:/\s*(mo|month|yr|year)|per\s*(month|year)|one-?time|lifetime)?", snippet, re.I)
        if m:
            amt = m.group(1).replace(" ", "")
            unit = (m.group(2) or m.group(3) or "").lower()
            full = m.group(0).lower()
            if unit in ("mo", "month"):
                return f"{amt}/月起"
            if unit in ("yr", "year"):
                return f"{amt}/年起"
            if "lifetime" in full or "one" in full:
                return f"{amt} 买断"
            return f"{amt}起"
        if "free" in snippet.lower():
            return "免费"

    mon = item.get("monetization") or ""
    if mon == "free_ad_none":
        return "免费"
    if mon == "one_time_digital":
        return "一次性付费"
    if mon == "usage_credits":
        return "积分/按量"
    if mon == "subscription_saas":
        return "订阅制(未抓到价)"
    if item.get("has_pricing"):
        return "见官网定价"
    return "未公开"


def extract_seo_hints_from_html(page_html: str) -> str:
    hints: List[str] = []
    # <meta name="keywords" content="...">
    m_kw = re.search(r'<meta[^>]+name=["\']keywords["\'][^>]+content=["\']([^"\']+)["\']', page_html, re.I)
    if not m_kw:
        m_kw = re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']keywords["\']', page_html, re.I)
    if m_kw:
        kw_raw = html_lib.unescape(m_kw.group(1)).strip()
        if kw_raw:
            hints.append(f"meta_keywords: {kw_raw[:180]}")

    # Extract H1 and top H2 headings
    h1s = [re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", " ", x))).strip()
           for x in re.findall(r"<h1[^>]*>(.*?)</h1>", page_html, re.S | re.I)[:2]]
    h1s = [x for x in h1s if 3 <= len(x) <= 100]
    if h1s:
        hints.append("h1: " + " | ".join(h1s))

    h2s = [re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", " ", x))).strip()
           for x in re.findall(r"<h2[^>]*>(.*?)</h2>", page_html, re.S | re.I)[:4]]
    h2s = [x for x in h2s if 3 <= len(x) <= 80]
    if h2s:
        hints.append("h2: " + " | ".join(h2s[:3]))

    return " ; ".join(hints)[:320]


def fallback_seo_keywords(item: Dict[str, Any]) -> List[str]:
    # Extract from meta_keywords if present in _seo_hints
    hints = item.get("_seo_hints") or ""
    m = re.search(r"meta_keywords:\s*([^;]+)", hints)
    if m:
        kws = [k.strip().lower() for k in m.group(1).split(",") if 2 <= len(k.strip()) <= 36]
        if kws:
            return kws[:5]

    # Fallback: build concise phrases from title/matched_keywords
    stop = {"the", "and", "for", "with", "your", "from", "that", "this", "into", "free", "best", "online", "app", "website", "platform", "software"}
    title = (item.get("title") or "").lower()
    words = [w for w in re.findall(r"[a-z0-9][a-z0-9\-]{2,}", title) if w not in stop]
    out: List[str] = []
    for kw in (item.get("matched_keywords") or []):
        if kw not in out:
            out.append(kw)
    for w in words:
        if w not in out:
            out.append(w)
        if len(out) >= 4:
            break
    return out[:4]


def probe_pricing_snippets(candidates: List[Dict[str, Any]], cfg: Dict[str, Any]) -> None:
    probe_cfg = cfg.get("pricing_probe") or {}
    if not probe_cfg.get("enabled", True) or not candidates:
        return

    max_sites = int(probe_cfg.get("max_sites", 18))
    timeout_s = int(probe_cfg.get("timeout_seconds", 8))
    targets = candidates[:max_sites]

    ssl_ctx = ssl.create_default_context()

    def _probe_one(item: Dict[str, Any]) -> None:
        target_url = item.get("pricing_url") or item.get("url")
        if not target_url:
            return
        try:
            req = urllib.request.Request(
                target_url,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
                },
            )
            with urllib.request.urlopen(req, timeout=timeout_s, context=ssl_ctx) as resp:
                raw = resp.read(180_000).decode("utf-8", errors="replace")
            snippet = extract_price_snippet_from_html(raw)
            item["_pricing_snippet"] = snippet
            item["_seo_hints"] = extract_seo_hints_from_html(raw)
            if not item.get("pricing_text"):
                item["pricing_text"] = guess_pricing_fallback(item, snippet)
        except Exception:
            if not item.get("pricing_text"):
                item["pricing_text"] = guess_pricing_fallback(item, "")

    print(f"[probe] Checking public pages (pricing + SEO hints) for {len(targets)} candidates...")
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(_probe_one, targets))
    found = sum(1 for x in targets if x.get("_pricing_snippet"))
    print(f"[probe] Extracted price snippets from {found}/{len(targets)} sites")


def has_mostly_chinese(text: str) -> bool:
    if not text:
        return False
    zh_chars = len(re.findall(r"[\u4e00-\u9fff]", text))
    return zh_chars >= max(4, int(len(text) * 0.25))


def translate_to_zh(text: str, timeout: int = 12) -> str:
    clean = (text or "").strip()
    if not clean or has_mostly_chinese(clean):
        return clean

    url = (
        "https://translate.googleapis.com/translate_a/single"
        "?client=gtx&sl=auto&tl=zh-CN&dt=t&q="
        + urllib.parse.quote(clean[:500])
    )
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        translated = "".join(seg[0] for seg in data[0] if seg and seg[0]).strip()
        if translated and translated != clean:
            return translated
    except Exception as exc:
        print(f"[warn] Google translate failed: {exc}", file=sys.stderr)

    try:
        mm_url = (
            "https://api.mymemory.translated.net/get?langpair=autodetect|zh-CN&q="
            + urllib.parse.quote(clean[:450])
        )
        req = urllib.request.Request(mm_url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            mm = json.loads(resp.read().decode("utf-8", errors="replace"))
        translated = (mm.get("responseData") or {}).get("translatedText", "").strip()
        if translated and "MYMEMORY WARNING" not in translated.upper():
            return translated
    except Exception as exc:
        print(f"[warn] MyMemory translate failed: {exc}", file=sys.stderr)

    return clean


def ensure_chinese_descriptions(items: List[Dict[str, Any]]) -> None:
    """Ensure every selected site has Chinese title, core_need, pricing_text & description."""
    def _fill_one(item: Dict[str, Any]) -> None:
        if item.get("ai_summary") and item.get("zh_title"):
            if not item.get("zh_description"):
                item["zh_description"] = item["ai_summary"]
        else:
            if item.get("ai_summary") and not item.get("zh_description"):
                item["zh_description"] = item["ai_summary"]
            title = item.get("title", "")
            desc = item.get("description", "")
            if not item.get("zh_description") and desc:
                item["zh_description"] = translate_to_zh(desc)
            if not item.get("zh_title") and title:
                item["zh_title"] = title if has_mostly_chinese(title) else translate_to_zh(title)

        if not item.get("core_need"):
            base = item.get("zh_title") or item.get("zh_description") or item.get("title") or ""
            # Strip product name prefix if present
            parts = re.split(r"[：:\-—|]", base, maxsplit=1)
            need = parts[1].strip() if len(parts) == 2 and len(parts[1].strip()) >= 4 else base
            item["core_need"] = need[:18] + ("…" if len(need) > 18 else "")

        if not item.get("pricing_text"):
            item["pricing_text"] = guess_pricing_fallback(item, item.get("_pricing_snippet", ""))

        if not item.get("seo_keywords"):
            item["seo_keywords"] = fallback_seo_keywords(item)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(_fill_one, items))


def enrich_with_llm(candidates: List[Dict[str, Any]], cfg: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Dict[str, str]]:
    default_brief = {
        "title": "这批新网站中，最值得看的机会",
        "intro": "除首页高质量新站外，本次同步扫描了「一次性付款」和「Web 实用工具」分类，按建议研究优先级排列。等级仅代表研究优先级，不代表可以直接开发。",
        "footnote": "以上收费信息来自各产品公开官网，尚未核实这些新站的实际订单和收入。",
    }
    llm_cfg = cfg.get("llm") or {}
    if not llm_cfg.get("enabled") or not candidates:
        return candidates, default_brief

    api_key = os.environ.get("LLM_API_KEY", "").strip()
    gh_token = os.environ.get("GITHUB_TOKEN", "").strip()

    if api_key:
        base_url = os.environ.get("LLM_BASE_URL", "").strip().rstrip("/") or "https://api.openai.com/v1"
        model = os.environ.get("LLM_MODEL", "").strip() or "gpt-4o-mini"
        provider_label = f"custom({model})"
    elif gh_token:
        api_key = gh_token
        base_url = os.environ.get("LLM_BASE_URL", "").strip().rstrip("/") or "https://models.github.ai/inference"
        model = os.environ.get("LLM_MODEL", "").strip() or "openai/gpt-4o-mini"
        provider_label = f"github-models({model})"
    else:
        print("[info] No LLM_API_KEY or GITHUB_TOKEN set; skipping LLM scoring.")
        return candidates, default_brief

    endpoint = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
    max_cand = int(llm_cfg.get("max_candidates", 18))
    min_ai_score = float(llm_cfg.get("min_ai_score", 5.5))
    user_focus = llm_cfg.get("user_focus", "")

    batch = candidates[:max_cand]
    compact = [
        {
            "domain": c["domain"],
            "product_name": c["product_name"],
            "title": c["title"],
            "description": c["description"][:260],
            "category": c["category_label"],
            "audience": c["audience_label"],
            "monetization": c["monetization_label"],
            "payments": c["payments"],
            "sources": c["sources"],
            "quality_score": c["quality_score"],
            "pricing_snippet": c.get("_pricing_snippet", "")[:320],
            "seo_hints": c.get("_seo_hints", "")[:260],
        }
        for c in batch
    ]

    prompt = (
        f"你是一名专注独立开发与细分 SaaS 机会的产品研究员。用户关注方向：{user_focus}\n"
        "请阅读下面这批刚上线的新网站（含抓取到的官网公开收费片段 `pricing_snippet` 与页面标题/SEO线索 `seo_hints`），输出一份高信息密度的**中文日报 Brief**。\n\n"
        "输出要求（严格 JSON）：\n"
        "1. `brief_intro`: 2 句自然精炼的中文导语（总计 45~90 字），总结今天这批站点里最值得留意的方向（例如在一次性付款、实用工具或某细分赛道冒出了什么垂直老需求），并说明下方按研究优先级排列。\n"
        "2. `items`: 对每个候选网站逐一输出：\n"
        "   - `domain`: 原样返回域名\n"
        "   - `product_name`: 简洁产品名（保留英文品牌名，如 CutListKit / Goodround，不要带副标题）\n"
        "   - `core_need`: 极简中文核心需求（6~14字，一眼看懂卖点，如「木工板材切割优化」「手写连笔字识别」「宠物服务商经营管理」）\n"
        "   - `pricing_text`: 极简公开收费（如「$4.99 解锁Pro」「£29/月起」「$5起积分包」「$99买断」「免费」）。**严禁编造价格数字**：只能提取 `pricing_snippet` 或简介里真实出现的金额；若未出现具体数字，请写「免费」「免费试用」或「未公开」。\n"
        "   - `grade`: 研究优先级初评，只能是 `S`、`A`、`B`、`C` 之一：\n"
        "       * `S`（极少数，通常 0~3 个）：切口极具体的垂直老需求/细分刚需工具，小团队可复刻且变现清晰\n"
        "       * `A`：需求清晰、产品形态扎实，值得重点研究\n"
        "       * `B`：有一定参考价值，但切口一般或偏红海\n"
        "       * `C`：同质化泛套壳、空壳或研究价值低\n"
        "   - `score`: 1.0~10.0 分（保留 1 位小数，用于同等级内排序）\n"
        "   - `seo_keywords`: 数组，提炼 3~5 个该网站核心承接的 **Google 真实搜索长尾 SEO 关键词**（英文站用英文小写短语如 `[\"plywood cut list optimizer\", \"sheet goods calculator\"]`，中文站用中文词；要具体、有搜索意图，不要写 `saas`、`website`、`tool` 这类宽泛词）。\n"
        "   - `zh_title`: 简洁中文标题「产品名：一句话定位」（<=26字）\n"
        "   - `summary`: 通顺的中文项目简介，说清做什么、怎么用、给谁用（30~65字）\n"
        "   - `angle`: 一句话犀利产品点评，点出机会切入点、可复刻性或风险点（20~45字）\n\n"
        '严格只返回 JSON 对象：{"brief_intro": "...", "items": [{"domain": "...", "product_name": "...", "core_need": "...", "pricing_text": "...", "grade": "A", "score": 8.2, "seo_keywords": ["keyword 1", "keyword 2"], "zh_title": "...", "summary": "...", "angle": "..."}]}\n\n'
        f"候选网站：\n{json.dumps(compact, ensure_ascii=False)}"
    )

    payload: Dict[str, Any] = {
        "model": model,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": "You are a senior indie product researcher writing concise Chinese briefs. Output strict valid JSON only."},
            {"role": "user", "content": prompt},
        ],
    }

    resp = None
    try:
        print(f"[llm] Requesting {provider_label} for {len(batch)} candidates...")
        try:
            resp = http_post_json(
                endpoint,
                payload,
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=75,
            )
        except urllib.error.HTTPError as first_exc:
            # Some OpenRouter/free models reject response_format; retry once without it
            if first_exc.code == 400 and "response_format" in payload:
                print("[warn] Retrying LLM call without response_format...", file=sys.stderr)
                payload.pop("response_format", None)
                resp = http_post_json(
                    endpoint,
                    payload,
                    headers={"Authorization": f"Bearer {api_key}"},
                    timeout=75,
                )
            else:
                raise

        content = resp["choices"][0]["message"]["content"]
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip())
        # Extract outer JSON object if any preamble slipped through
        m_json = re.search(r"\{.*\}", content, re.S)
        parsed = json.loads(m_json.group(0) if m_json else content)
        ai_map = {normalize_domain(item["domain"]): item for item in parsed.get("items", []) if "domain" in item}
        if parsed.get("brief_intro"):
            default_brief["intro"] = str(parsed["brief_intro"]).strip()
        print(f"[llm] Successfully scored {len(ai_map)}/{len(batch)} sites via {provider_label}")
    except urllib.error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            pass
        print(f"[warn] LLM scoring failed ({provider_label}): HTTP {exc.code} | {err_body}", file=sys.stderr)
        return candidates, default_brief
    except Exception as exc:
        print(f"[warn] LLM scoring failed ({provider_label}): {exc}", file=sys.stderr)
        return candidates, default_brief

    enriched = []
    fallback_all = []
    for c in batch:
        ai = ai_map.get(c["domain"])
        if ai:
            s = float(ai.get("score") or 0)
            g = str(ai.get("grade") or "").strip().upper()
            if g not in ("S", "A", "B", "C"):
                g = "S" if s >= 8.5 else ("A" if s >= 7.5 else ("B" if s >= 6.0 else "C"))
            c["ai_score"] = round(s, 1)
            c["grade"] = g
            if ai.get("product_name"):
                c["product_name"] = str(ai["product_name"]).strip()[:28]
            if ai.get("core_need"):
                c["core_need"] = str(ai["core_need"]).strip()[:24]
            if ai.get("pricing_text"):
                c["pricing_text"] = str(ai["pricing_text"]).strip()[:22]
            if isinstance(ai.get("seo_keywords"), list):
                c["seo_keywords"] = [str(k).strip() for k in ai["seo_keywords"] if str(k).strip()][:5]
            if ai.get("zh_title"):
                c["zh_title"] = str(ai["zh_title"]).strip()
            c["ai_summary"] = str(ai.get("summary") or "").strip()
            if c["ai_summary"]:
                c["zh_description"] = c["ai_summary"]
            c["ai_angle"] = str(ai.get("angle") or "").strip()
            fallback_all.append(c)
            if g == "C" or s < min_ai_score:
                continue
        else:
            fallback_all.append(c)
        enriched.append(c)

    result = enriched if len(enriched) >= 5 else fallback_all
    result.sort(
        key=lambda x: (
            GRADE_RANK.get(x.get("grade", ""), 0),
            x["ai_score"] if x["ai_score"] is not None else x["rule_score"] / 10.0,
            x["rule_score"],
        ),
        reverse=True,
    )
    return result, default_brief


def parse_bark_target(bark_key: str) -> Tuple[str, str]:
    raw = bark_key.strip()
    if raw.startswith("http://") or raw.startswith("https://"):
        parsed = urllib.parse.urlparse(raw)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        segments = [seg for seg in parsed.path.split("/") if seg]
        if not segments:
            return f"{origin}/push", ""
        return f"{origin}/push", segments[0]
    device_key = raw.strip("/").split("/")[0]
    return "https://api.day.app/push", device_key


def send_bark_notification(items: List[Dict[str, Any]], niches: List[Dict[str, Any]], cfg: Dict[str, Any], dry_run: bool = False) -> None:
    bark_key = os.environ.get("BARK_KEY", "").strip()
    site_url = os.environ.get("SITE_URL", "").strip()
    if site_url and not site_url.startswith(("http://", "https://")):
        site_url = f"https://{site_url}"
    top_n = int(cfg.get("bark_top_preview", 4))

    if not items:
        print("[info] No new qualified sites today; skipping Bark push.")
        return

    s_cnt = sum(1 for x in items if x.get("grade") == "S")
    a_cnt = sum(1 for x in items if x.get("grade") == "A")
    if s_cnt or a_cnt:
        title = f"📡 新站机会 Brief · S级{s_cnt} / A级{a_cnt} (共{len(items)}个)"
    else:
        title = f"📡 新站雷达日报 · 今日精选 {len(items)} 个"

    lines = []
    for idx, item in enumerate(items[:top_n], 1):
        grade = item.get("grade") or "B"
        name = item.get("product_name") or item["domain"]
        need = item.get("core_need") or item.get("ai_summary") or item.get("zh_title") or item["title"]
        if len(need) > 22:
            need = need[:21] + "…"
        price = item.get("pricing_text") or ""
        price_str = f" ({price})" if price and price != "未公开" else ""
        lines.append(f"{idx}. [{grade}] {name} · {need}{price_str}")

    if niches:
        hot = " / ".join(f"{n['keyword']}({n['delta']})" for n in niches[:3])
        lines.append(f"🔥 7日热词: {hot}")

    body = "\n".join(lines)

    payload: Dict[str, Any] = {
        "title": title,
        "body": body,
        "group": "NewSiteRadar",
        "sound": os.environ.get("BARK_SOUND", "minuet"),
        "badge": len(items),
    }
    if site_url:
        payload["url"] = site_url

    if dry_run or not bark_key:
        print("[dry-run] Bark notification preview:")
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        if not bark_key and not dry_run:
            print("[info] Set BARK_KEY env var to send real iOS push via Bark.")
        return

    endpoint, device_key = parse_bark_target(bark_key)
    if not device_key:
        print("[error] BARK_KEY appears empty or malformed.", file=sys.stderr)
        sys.exit(1)
    payload["device_key"] = device_key

    try:
        res = http_post_json(endpoint, payload, timeout=15)
        print(f"[ok] Bark push sent: {res}")
    except urllib.error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace")
            if device_key:
                err_body = err_body.replace(device_key, "***")
        except Exception:
            pass
        print(f"[error] Bark push failed: HTTP {exc.code} {exc.reason} | {err_body}", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        print(f"[error] Bark push failed: {exc}", file=sys.stderr)
        sys.exit(1)


def save_outputs(
    items: List[Dict[str, Any]],
    niches: List[Dict[str, Any]],
    brief: Dict[str, str],
    raw_count: int,
    cfg: Dict[str, Any],
    date_str: str,
) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)

    # Strip internal scratch fields before saving public JSON
    clean_items = [{k: v for k, v in item.items() if not k.startswith("_")} for item in items]

    now_iso = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds")
    doc = {
        "date": date_str,
        "updated_at": now_iso,
        "site_title": cfg.get("site_title", "新站雷达日报"),
        "brief": brief,
        "stats": {
            "scanned": raw_count,
            "selected": len(clean_items),
            "grade_s": sum(1 for x in clean_items if x.get("grade") == "S"),
            "grade_a": sum(1 for x in clean_items if x.get("grade") == "A"),
            "with_payment": sum(1 for x in clean_items if x.get("payments")),
            "with_pricing": sum(1 for x in clean_items if x.get("has_pricing")),
            "ai_enabled": any(x.get("ai_score") is not None for x in clean_items),
        },
        "rising_niches": niches,
        "items": clean_items,
    }

    (DATA_DIR / "latest.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    (HISTORY_DIR / f"{date_str}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")

    keep_days = int(cfg.get("history_keep_days", 14))
    cutoff = (dt.date.today() - dt.timedelta(days=keep_days)).isoformat()
    dates = []
    for p in sorted(HISTORY_DIR.glob("*.json"), reverse=True):
        d = p.stem
        if d < cutoff:
            p.unlink(missing_ok=True)
        else:
            dates.append(d)

    index = {
        "latest_date": date_str,
        "updated_at": now_iso,
        "dates": dates,
    }
    (DATA_DIR / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch New Site Radar, probe pricing, build Brief & push via Bark.")
    parser.add_argument("--dry-run", action="store_true", help="Do not send real Bark push")
    parser.add_argument("--ignore-seen", action="store_true", help="Ignore seen_domains.json (useful for re-running today)")
    parser.add_argument("--skip-push", action="store_true", help="Only fetch and write JSON, do not send Bark push")
    parser.add_argument("--push-only", action="store_true", help="Send Bark push from existing docs/data/latest.json")
    args = parser.parse_args()

    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))

    if args.push_only:
        latest_path = DATA_DIR / "latest.json"
        if not latest_path.exists():
            print("[warn] docs/data/latest.json does not exist; nothing to push.")
            return
        doc = json.loads(latest_path.read_text(encoding="utf-8"))
        send_bark_notification(doc.get("items", []), doc.get("rising_niches", []), cfg, dry_run=args.dry_run)
        return

    date_str = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date().isoformat()

    raw_items: List[Dict[str, Any]] = []
    for src in cfg.get("sources", []):
        print(f"[fetch] {src['name']}: {src['url']} (pages={src.get('pages', 1)})")
        batch = fetch_sites_from_url(src["url"], src["name"], pages=int(src.get("pages", 1)))
        print(f"        got {len(batch)} rows")
        raw_items.extend(batch)
        time.sleep(2.0)

    niches = fetch_rising_niches(
        cfg.get("rising_niches_url", "https://newsiteradar.app/en/niches?period=rising"),
        limit=int(cfg.get("rising_niches_limit", 12)),
    )
    print(f"[fetch] rising niches: {len(niches)}")

    if not raw_items:
        print("[warn] Fetched 0 rows (possible rate limit or network issue); keeping existing docs/data/latest.json untouched.", file=sys.stderr)
        return

    seen = load_seen_domains(int(cfg.get("seen_keep_days", 30)))
    candidates = filter_and_rank(raw_items, cfg, seen, ignore_seen=args.ignore_seen)
    print(f"[filter] {len(raw_items)} raw -> {len(candidates)} qualified candidates")

    probe_pricing_snippets(candidates, cfg)
    enriched, brief = enrich_with_llm(candidates, cfg)

    max_items = int(cfg.get("max_items_per_day", 10))
    selected = enriched[:max_items]
    ensure_chinese_descriptions(selected)
    print(f"[select] final {len(selected)} items for {date_str}")

    if selected:
        for item in selected:
            seen[item["domain"]] = date_str
        save_seen_domains(seen)

    save_outputs(selected, niches, brief, len(raw_items), cfg, date_str)
    if not args.skip_push:
        send_bark_notification(selected, niches, cfg, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
