#!/usr/bin/env python3
"""
New Site Radar -> Filter & Score -> Static H5 JSON + iOS Bark Push
Zero external dependencies (Python 3.9+ stdlib only).
"""

import argparse
import datetime as dt
import difflib
import html as html_lib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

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
    "utility_tool": "效率工具",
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


def http_post_json(url: str, payload: Dict[str, Any], headers: Optional[Dict[str, str]] = None, timeout: int = 45) -> Dict[str, Any]:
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


def fetch_sites_from_url(base_url: str, pages: int = 1) -> List[Dict[str, Any]]:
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
    # Quality is the main driver (up to 60 points)
    score += min(60.0, (q / 3.0) * 60.0)
    if q >= 2.5:
        reasons.append(f"高质量 Q{q:.1f}")

    cat = site.get("category") or ""
    if cat in ("saas", "ai_tool", "devtool", "utility_tool"):
        score += 10.0

    # Payment & pricing act as light bonus signals rather than hard filters
    payments = site.get("payments") or []
    if payments:
        pay_names = [PAYMENT_LABELS.get(p, p) for p in payments]
        score += 6.0
        reasons.append("已接 " + "/".join(pay_names[:2]))

    if site.get("has_pricing"):
        score += 4.0
        if not payments:
            reasons.append("含定价页")

    mon = site.get("monetization") or ""
    if mon in ("subscription_saas", "usage_credits", "one_time_digital"):
        score += 4.0

    domain = normalize_domain(site.get("domain", ""))
    pref_tlds = filters.get("preferred_tlds") or []
    if any(domain.endswith(tld) for tld in pref_tlds):
        score += 4.0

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


def filter_and_rank(raw_items: List[Dict[str, Any]], cfg: Dict[str, Any], seen: Dict[str, str], ignore_seen: bool = False) -> List[Dict[str, Any]]:
    filters = cfg["filters"]
    min_q = float(filters.get("min_quality", 2.0))
    req_pay_below = float(filters.get("require_payment_or_pricing_below_quality", 2.45))
    allowed_cats = set(filters.get("allowed_categories") or [])
    excluded_cats = set(filters.get("excluded_categories") or [])
    excluded_mon = set(filters.get("excluded_monetization") or [])
    exclude_kws = [k.lower() for k in (filters.get("exclude_keywords") or [])]
    sim_threshold = float(filters.get("title_similarity_threshold", 0.72))

    # Deduplicate raw items by root domain (prefer richer record)
    by_domain: Dict[str, Dict[str, Any]] = {}
    for item in raw_items:
        dom = normalize_domain(item.get("domain", ""))
        if not dom:
            continue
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
        if q < req_pay_below and not payments and not has_pricing:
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

        kept.append(
            {
                "domain": dom,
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
                "rule_score": scored["rule_score"],
                "reasons": scored["reasons"],
                "matched_keywords": scored["matched_keywords"],
                "zh_title": "",
                "zh_description": "",
                "ai_score": None,
                "ai_summary": "",
                "ai_angle": "",
            }
        )

    kept.sort(key=lambda x: (x["rule_score"], x["quality_score"]), reverse=True)
    return kept


def has_mostly_chinese(text: str) -> bool:
    if not text:
        return False
    zh_chars = len(re.findall(r"[\u4e00-\u9fff]", text))
    return zh_chars >= max(4, int(len(text) * 0.25))


def translate_to_zh(text: str, timeout: int = 12) -> str:
    clean = (text or "").strip()
    if not clean or has_mostly_chinese(clean):
        return clean

    # 1. Google Translate public endpoint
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

    # 2. Fallback: MyMemory free translation API (works reliably from cloud/CI IPs)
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
    """Ensure every selected site has a readable Chinese title & description."""
    from concurrent.futures import ThreadPoolExecutor

    def _translate_item(item: Dict[str, Any]) -> None:
        if item.get("ai_summary") and item.get("zh_title"):
            if not item.get("zh_description"):
                item["zh_description"] = item["ai_summary"]
            return

        if item.get("ai_summary") and not item.get("zh_description"):
            item["zh_description"] = item["ai_summary"]

        title = item.get("title", "")
        desc = item.get("description", "")
        if not item.get("zh_description") and desc:
            item["zh_description"] = translate_to_zh(desc)
        if not item.get("zh_title") and title:
            item["zh_title"] = title if has_mostly_chinese(title) else translate_to_zh(title)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(_translate_item, items))


def enrich_with_llm(candidates: List[Dict[str, Any]], cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    llm_cfg = cfg.get("llm") or {}
    if not llm_cfg.get("enabled") or not candidates:
        return candidates

    api_key = os.environ.get("LLM_API_KEY", "").strip()
    gh_token = os.environ.get("GITHUB_TOKEN", "").strip()

    if api_key:
        base_url = os.environ.get("LLM_BASE_URL", "").strip().rstrip("/") or "https://api.openai.com/v1"
        model = os.environ.get("LLM_MODEL", "").strip() or "gpt-4o-mini"
        provider_label = f"custom({model})"
    elif gh_token:
        # Built-in free GitHub Models inference in GitHub Actions (requires `models: read`)
        api_key = gh_token
        base_url = os.environ.get("LLM_BASE_URL", "").strip().rstrip("/") or "https://models.github.ai/inference"
        model = os.environ.get("LLM_MODEL", "").strip() or "openai/gpt-4o-mini"
        provider_label = f"github-models({model})"
    else:
        print("[info] No LLM_API_KEY or GITHUB_TOKEN set; skipping LLM scoring.")
        return candidates

    endpoint = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
    max_cand = int(llm_cfg.get("max_candidates", 20))
    min_ai_score = float(llm_cfg.get("min_ai_score", 6.0))
    user_focus = llm_cfg.get("user_focus", "")

    batch = candidates[:max_cand]
    compact = [
        {
            "domain": c["domain"],
            "title": c["title"],
            "description": c["description"][:280],
            "category": c["category_label"],
            "audience": c["audience_label"],
            "monetization": c["monetization_label"],
            "payments": c["payments"],
            "quality_score": c["quality_score"],
            "has_pricing": c["has_pricing"],
        }
        for c in batch
    ]

    prompt = (
        f"你是一名资深独立开发者与产品分析师。用户关注方向：{user_focus}\n"
        "请阅读下面这批刚上线的新网站（可能是英文/西语/法语等），全部用**自然流畅的简体中文**逐个输出：\n"
        "- domain: 原样返回域名\n"
        "- score: 1-10分（保留1位小数）。解决具体痛点、产品形态清晰的给高分；空壳/同质化套壳给低分。\n"
        "- zh_title: 简洁的中文标题，格式如「产品名：一句话定位」（<=26字，保留英文品牌名）。\n"
        "- summary: 清晰的中文项目简介，说清楚它是做什么的、怎么用、给谁用（30~65字）。\n"
        "- angle: 一句话犀利产品点评，指出它的亮点、切入角度或潜在不足（20~45字）。\n"
        "严格只返回 JSON 对象：{\"items\": [{\"domain\": \"...\", \"score\": 8.2, \"zh_title\": \"...\", \"summary\": \"...\", \"angle\": \"...\"}]}\n\n"
        f"候选网站：\n{json.dumps(compact, ensure_ascii=False)}"
    )

    payload = {
        "model": model,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": "You are a Chinese product analyst. Output strict valid JSON only."},
            {"role": "user", "content": prompt},
        ],
    }

    try:
        print(f"[llm] Requesting {provider_label} for {len(batch)} candidates...")
        resp = http_post_json(
            endpoint,
            payload,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=60,
        )
        content = resp["choices"][0]["message"]["content"]
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip())
        parsed = json.loads(content)
        ai_map = {normalize_domain(item["domain"]): item for item in parsed.get("items", []) if "domain" in item}
        print(f"[llm] Successfully scored {len(ai_map)}/{len(batch)} sites via {provider_label}")
    except urllib.error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            pass
        print(f"[warn] LLM scoring failed ({provider_label}): HTTP {exc.code} | {err_body}", file=sys.stderr)
        return candidates
    except Exception as exc:
        print(f"[warn] LLM scoring failed ({provider_label}): {exc}", file=sys.stderr)
        return candidates

    enriched = []
    fallback_all = []
    for c in batch:
        ai = ai_map.get(c["domain"])
        if ai:
            s = float(ai.get("score") or 0)
            c["ai_score"] = round(s, 1)
            if ai.get("zh_title"):
                c["zh_title"] = str(ai["zh_title"]).strip()
            c["ai_summary"] = str(ai.get("summary") or "").strip()
            if c["ai_summary"]:
                c["zh_description"] = c["ai_summary"]
            c["ai_angle"] = str(ai.get("angle") or "").strip()
            fallback_all.append(c)
            if s < min_ai_score:
                continue
        else:
            fallback_all.append(c)
        enriched.append(c)

    result = enriched if len(enriched) >= 5 else fallback_all
    result.sort(
        key=lambda x: (x["ai_score"] if x["ai_score"] is not None else x["rule_score"] / 10.0, x["rule_score"]),
        reverse=True,
    )
    return result


def parse_bark_target(bark_key: str) -> tuple:
    """Parse raw device key or full Bark URL (even with trailing demo path) into (push_endpoint, device_key)."""
    raw = bark_key.strip()
    if raw.startswith("http://") or raw.startswith("https://"):
        parsed = urllib.parse.urlparse(raw)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        segments = [seg for seg in parsed.path.split("/") if seg]
        # Strip trailing '/push' if user pasted /push, otherwise first path segment is the device key
        if not segments:
            return f"{origin}/push", ""
        device_key = segments[0]
        return f"{origin}/push", device_key
    # Handle if user accidentally pasted key/some-text without scheme
    device_key = raw.strip("/").split("/")[0]
    return "https://api.day.app/push", device_key


def send_bark_notification(items: List[Dict[str, Any]], niches: List[Dict[str, Any]], cfg: Dict[str, Any], dry_run: bool = False) -> None:
    bark_key = os.environ.get("BARK_KEY", "").strip()
    site_url = os.environ.get("SITE_URL", "").strip()
    if site_url and not site_url.startswith(("http://", "https://")):
        site_url = f"https://{site_url}"
    top_n = int(cfg.get("bark_top_preview", 3))

    if not items:
        print("[info] No new qualified sites today; skipping Bark push.")
        return

    title = f"📡 新站雷达 · 今日精选 {len(items)} 个"
    lines = []
    for idx, item in enumerate(items[:top_n], 1):
        tag = f"AI {item['ai_score']}" if item.get("ai_score") is not None else f"Q{item['quality_score']}"
        pay = f" · {'/'.join(item['payments'][:1])}" if item.get("payments") else ""
        summary = item.get("ai_summary") or item.get("zh_description") or item.get("zh_title") or item.get("title") or item["domain"]
        if len(summary) > 38:
            summary = summary[:37] + "…"
        lines.append(f"{idx}. {item['domain']} ({tag}{pay})\n   {summary}")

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
    raw_count: int,
    cfg: Dict[str, Any],
    date_str: str,
) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)

    now_iso = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds")
    doc = {
        "date": date_str,
        "updated_at": now_iso,
        "site_title": cfg.get("site_title", "新站雷达日报"),
        "stats": {
            "scanned": raw_count,
            "selected": len(items),
            "with_payment": sum(1 for x in items if x.get("payments")),
            "with_pricing": sum(1 for x in items if x.get("has_pricing")),
            "ai_enabled": any(x.get("ai_score") is not None for x in items),
        },
        "rising_niches": niches,
        "items": items,
    }

    (DATA_DIR / "latest.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    (HISTORY_DIR / f"{date_str}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")

    # Prune old history & update manifest index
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
    parser = argparse.ArgumentParser(description="Fetch New Site Radar, filter, generate H5 JSON, and push via Bark.")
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
        batch = fetch_sites_from_url(src["url"], pages=int(src.get("pages", 1)))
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

    enriched = enrich_with_llm(candidates, cfg)
    max_items = int(cfg.get("max_items_per_day", 12))
    selected = enriched[:max_items]
    ensure_chinese_descriptions(selected)
    print(f"[select] final {len(selected)} items for {date_str}")

    if selected:
        for item in selected:
            seen[item["domain"]] = date_str
        save_seen_domains(seen)

    save_outputs(selected, niches, len(raw_items), cfg, date_str)
    if not args.skip_push:
        send_bark_notification(selected, niches, cfg, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
