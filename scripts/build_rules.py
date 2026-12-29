#!/usr/bin/env python3
"""Pre-compiled, conflict-free, CloudKit-safe Anywhere (.arrs) rule builder.

Zero external dependencies (Python 3.9+ standard library only).
Produces 6 compact, high-cohesion rule sets tuned for Anywhere 3.1+:
  1. AI-Suite.arrs      (Tier 2, pinned to AI node, includes Meta & AI processes)
  2. Drive-Suite.arrs   (Tier 2, pinned to dedicated Google Drive node)
  3. Pinned-Proxy.arrs  (Tier 2, pinned to primary fixed node: AppleProxy/GitHub/Notion/Z-Library)
  4. Reject-All.arrs    (Tier 2, routing=2 REJECT, includes active module Reject sets)
  5. Direct-All.arrs    (Tier 2, routing=1 DIRECT, Apple/Gov/Edu/Law/CN/Apps)
  6. Global-Proxy.arrs  (Tier 3, routing=0 Default, MS/CF/TG-IPv6/Scholar)

All outputs are guaranteed to:
- Have zero exact-key conflicts across Tier 2 sets.
- Convert WeChat 3-octet IP keywords into standard IPv4 /24 CIDRs.
- Promote full-domain Reject keywords into fast suffix rules.
- Apply mathematically sound Trie parent-subsumption & Patricia CIDR collapse.
- Stay well below Anywhere CloudSync's 900,000-byte ZPAYLOAD limit (< 750,000 bytes).
"""
from __future__ import annotations

import argparse
import base64
import bisect
import collections
import concurrent.futures
import datetime
import gzip
import http.client
import io
import ipaddress
import json
import os
import pathlib
import random
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from typing import Iterable, Optional

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
CUSTOM_DIR = REPO_ROOT / "custom"
ICONS_DIR = REPO_ROOT / "icons"
RULES_DIR = REPO_ROOT / "rules"
RAW_BASE = "https://raw.githubusercontent.com/HuYang-oss/anywhere-rules/main/rules/"

CLOUDKIT_HARD_LIMIT = 900_000
CLOUDKIT_SAFE_LIMIT = 750_000
MAX_RULE_COUNT = 150_000

CHIKACYA = "https://raw.githubusercontent.com/chikacya/anywhere-rules/main/"
BK7 = "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/Surge/"
SKK = "https://ruleset.skk.moe/List/non_ip/"

UPSTREAM_SOURCES = {
    "AI-Suite": [
        ("arrs", CHIKACYA + "rules/common/ChatGPT.arrs"),
        ("arrs", CHIKACYA + "rules/common/Claude.arrs"),
        ("arrs", CHIKACYA + "rules/common/Gemini.arrs"),
        ("arrs", CHIKACYA + "rules/common/Grok.arrs"),
        ("arrs", CHIKACYA + "rules/common/Muse.arrs"),
        ("arrs", CHIKACYA + "rules/common/Perplexity.arrs"),
        ("arrs", CHIKACYA + "rules/common/Cursor.arrs"),
        ("arrs", CHIKACYA + "rules/common/AI.arrs"),
        ("arrs", "https://raw.githubusercontent.com/lovebaba1069/anywhere-direct-rules/main/rules/Meta-Apps.arrs"),
        ("arrs", CHIKACYA + "rules/common/Instagram.arrs"),
        ("arrs", CHIKACYA + "rules/common/Facebook.arrs"),
    ],
    "Drive-Suite": [],
    "Pinned-Proxy": [
        ("arrs", CHIKACYA + "rules/common/AppleProxy.arrs"),
        ("surge", BK7 + "GitHub/GitHub.list"),
        ("surge", BK7 + "Notion/Notion.list"),
    ],
    "Reject-All": [
        ("arrs", CHIKACYA + "rules/common/Reject.arrs"),
        ("arrs", CHIKACYA + "rules/common/Ads_AWAvenue.arrs"),
        ("arrs", CHIKACYA + "rules/common/PCDN.arrs"),
        ("surge", SKK + "reject-no-drop.conf"),
        ("surge", SKK + "sogouinput.conf"),
    ],
    "Direct-All": [
        ("arrs", CHIKACYA + "rules/common/Lan.arrs"),
        ("arrs", CHIKACYA + "rules/common/Direct.arrs"),
        ("arrs", CHIKACYA + "rules/common/AppleCN.arrs"),
        ("arrs", CHIKACYA + "rules/common/AppleServices.arrs"),
        ("arrs", CHIKACYA + "rules/common/WeChat.arrs"),
        ("arrs", CHIKACYA + "rules/common/Bilibili.arrs"),
        ("arrs", CHIKACYA + "rules/common/ChinaDomain.arrs"),
        ("arrs", CHIKACYA + "rules/common/Geosite_CN.arrs"),
        ("arrs", CHIKACYA + "rules/common/ChinaIP.arrs"),
        ("surge", SKK + "domestic.conf"),
        ("surge", SKK + "direct.conf"),
        ("v2ray", "https://raw.githubusercontent.com/Loyalsoldier/v2ray-rules-dat/release/apple-cn.txt"),
    ],
    "Global-Proxy": [
        ("arrs", CHIKACYA + "rules/common/Microsoft.arrs"),
        ("arrs", CHIKACYA + "rules/common/Cloudflare.arrs"),
        ("arrs", CHIKACYA + "rules/common/Telegram.arrs"),
        ("surge", BK7 + "Scholar/Scholar.list"),
    ],
}

# Active modules whose companion Reject routing rules must be elevated into Reject-All
# so Geosite_CN/ChinaIP no longer override them in Tier 2.
ACTIVE_REJECT_MODULES = [
    CHIKACYA + "modules/HTTPDNSBlock.amod",
    CHIKACYA + "modules/QQMusicBlockAD.amod",
    CHIKACYA + "modules/JDPriceUnlock.amod",
    CHIKACYA + "modules/BilibiliBlockAD.amod",
    CHIKACYA + "modules/XiaohongshuBlockAD.amod",
    CHIKACYA + "modules/DidiBlockAD.amod",
    CHIKACYA + "modules/AmapBlockAD.amod",
    CHIKACYA + "modules/iRingoWeatherKitArg.amod",
]

SET_META = {
    "AI-Suite": {
        "name": "AI · 专线",
        "routing": 0,
        "description": "ChatGPT / Claude / Gemini / Grok / Muse / Meta / AI 客户端进程统一专线",
    },
    "Drive-Suite": {
        "name": "网盘 · Google Drive",
        "routing": 0,
        "description": "Google Drive 桌面端进程 + Drive / Docs / Sheets / Slides 套件专属分流",
    },
    "Pinned-Proxy": {
        "name": "主力 · 固定",
        "routing": 0,
        "description": "AppleProxy (保留 apple.news) / GitHub (精确无关键词) / Notion / Z-Library (含进程锁)",
    },
    "Reject-All": {
        "name": "拦截 · 净化",
        "routing": 2,
        "description": "广告 / AWAvenue / PCDN / 搜狗隐私 / 活跃模块 Reject 提权收口 (含防误杀白名单)",
    },
    "Direct-All": {
        "name": "直连 · 国内与学术",
        "routing": 1,
        "description": "Apple 精细直连 / 党政教育 / 法学学术 / 高频应用 / 国内大模型与 CN 域名 IP",
    },
    "Global-Proxy": {
        "name": "代理 · 国际补充",
        "routing": 0,
        "description": "Tier 3 默认层: Microsoft / Cloudflare / Telegram IPv6 / 外文学术",
    },
}

AI_EXCLUDED = {
    (2, "api.github.com"),
    (2, "static.cloudflareinsights.com"),
    (2, "identrust.com"),
    (2, "anthropic.com.cn"),
    (4, "claude"),  # Avoid process override hijacking Bailian / DeepSeek direct routes
}

PINNED_EXCLUDED = {
    (3, "github"),  # Drop broad keyword to avoid false hits & Aho-Corasick overhead
}

DIRECT_EXCLUDED_PROCESSES = {
    "clash", "clashx", "ss-local", "trojan", "trojan-go", "v2ray", "xray",
    "privoxy", "cloudflared", "aria2c", "fdm", "folx",
}

# Only genuine host labels (ASCII letters/digits/hyphens/dots, punycode allowed).
DOMAIN_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$")
THREE_OCTET_KW_RE = re.compile(r"^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.$")
FULL_DOMAIN_KW_RE = re.compile(r"^[a-z0-9-]+(?:\.[a-z0-9-]+){2,}$")


# --- Fetch layer -----------------------------------------------------------
# 2026-12-26 incident: 8 parallel connections to raw.githubusercontent.com
# tripped the CDN's per-client connection cap (HTTP 503 "Backend.max_conn
# reached"). Defences, in order of importance:
#   1. Per-host concurrency cap (the actual root-cause fix).
#   2. More retries with exponential backoff + full jitter, so simultaneous
#      failures do not retry in lockstep and re-trip the cap.
#   3. Retry only transient failures (408/425/429/5xx + network errors);
#      other 4xx mean the URL is gone/renamed and retrying only wastes time.
#   4. Honour Retry-After when the server sends one (capped).
#   5. gzip transfer encoding: rule files compress ~10x, shortening the time
#      each connection is held open.
FETCH_MAX_ATTEMPTS = 6
FETCH_TIMEOUT_S = 20
FETCH_MAX_BYTES = 16 * 1024 * 1024  # 16 MiB cap (largest upstream is ~300 KiB uncompressed)
FETCH_BACKOFF_BASE_S = 1.0
FETCH_BACKOFF_CAP_S = 30.0
RETRYABLE_HTTP = {408, 425, 429, 500, 502, 503, 504}
_HOST_LIMITS = {"raw.githubusercontent.com": 3}
_HOST_LIMIT_DEFAULT = 2
_host_semaphores: dict[str, threading.BoundedSemaphore] = {}
_host_semaphores_lock = threading.Lock()


def _host_semaphore(url: str) -> threading.BoundedSemaphore:
    host = urllib.parse.urlsplit(url).hostname or ""
    with _host_semaphores_lock:
        sem = _host_semaphores.get(host)
        if sem is None:
            sem = threading.BoundedSemaphore(_HOST_LIMITS.get(host, _HOST_LIMIT_DEFAULT))
            _host_semaphores[host] = sem
        return sem


def _retry_after_s(exc: urllib.error.HTTPError) -> Optional[float]:
    raw = exc.headers.get("Retry-After") if exc.headers else None
    if not raw:
        return None
    try:
        return min(max(float(raw), 0.0), FETCH_BACKOFF_CAP_S)
    except ValueError:
        return None  # HTTP-date form: fall back to computed backoff


def fetch_text(url: str, max_attempts: int = FETCH_MAX_ATTEMPTS) -> str:
    last_err: Optional[Exception] = None
    sem = _host_semaphore(url)
    for attempt in range(1, max_attempts + 1):
        wait: Optional[float] = None
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "AnywhereRulesCompiler/1.0 (+https://github.com/HuYang-oss/anywhere-rules)",
                    "Accept-Encoding": "gzip",
                },
            )
            with sem, urllib.request.urlopen(req, timeout=FETCH_TIMEOUT_S) as resp:
                raw = resp.read(FETCH_MAX_BYTES + 1)
                if len(raw) > FETCH_MAX_BYTES:
                    raise ValueError(f"response exceeds {FETCH_MAX_BYTES} bytes limit")
                if (resp.headers.get("Content-Encoding") or "").lower() == "gzip":
                    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as gz:
                        body = gz.read(FETCH_MAX_BYTES + 1)
                    if len(body) > FETCH_MAX_BYTES:
                        raise ValueError(f"decompressed response exceeds {FETCH_MAX_BYTES} bytes limit")
                else:
                    body = raw
                content_type = (resp.headers.get("Content-Type") or "").lower()
                text = body.decode("utf-8-sig", errors="replace")
                head = text.lstrip()[:64].lower()
                if "text/html" in content_type or head.startswith(("<!doctype html", "<html")):
                    raise OSError(f"Soft-error HTML page returned with HTTP 200 from {url}")
                return text
        except ValueError as exc:
            raise RuntimeError(f"Failed to fetch {url}: {exc} (not retryable)") from exc
        except urllib.error.HTTPError as exc:
            last_err = exc
            if exc.code not in RETRYABLE_HTTP:
                raise RuntimeError(f"Failed to fetch {url}: HTTP {exc.code} {exc.reason} (not retryable)") from exc
            wait = _retry_after_s(exc)
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError, EOFError, zlib.error) as exc:
            last_err = exc
        if attempt < max_attempts:
            if wait is None:
                ceiling = min(FETCH_BACKOFF_CAP_S, FETCH_BACKOFF_BASE_S * 2 ** (attempt - 1))
                wait = random.uniform(0, ceiling)  # full jitter
            print(f"  [retry] attempt {attempt}/{max_attempts} failed for {url.rsplit('/', 1)[-1]}"
                  f" ({last_err}); waiting {wait:.1f}s", file=sys.stderr)
            time.sleep(wait)
    raise RuntimeError(f"Failed to fetch {url} after {max_attempts} attempts: {last_err}")


def normalize_domain(raw: str) -> Optional[str]:
    d = raw.strip().lower().strip(".")
    if d.startswith("*."):
        d = d[2:]
    if not d or "skk.moe" in d or "/" in d or ":" in d or " " in d:
        return None
    if not DOMAIN_RE.match(d):
        return None
    # Reject bare TLDs? Keep punycode TLDs like xn--zfr164b (政务) / xn--55qw42g (公益) and local/lan
    return d


def normalize_cidr(raw: str, expected_version: int) -> Optional[tuple[int, str]]:
    s = raw.strip()
    if "/" not in s:
        s = s + ("/32" if expected_version == 4 else "/128")
    try:
        net = ipaddress.ip_network(s, strict=False)
    except ValueError:
        return None
    if net.version != expected_version:
        return None
    return (0 if expected_version == 4 else 1, str(net))


def normalize_rule(rtype: int, raw_val: str, source_tag: str = "") -> Optional[tuple[int, str]]:
    val = raw_val.strip()
    if not val:
        return None
    if rtype == 0:
        return normalize_cidr(val, 4)
    if rtype == 1:
        return normalize_cidr(val, 6)
    if rtype == 2:
        d = normalize_domain(val)
        return (2, d) if d else None
    if rtype == 3:
        kw = val.lower().strip()
        if not kw or "skk.moe" in kw:
            return None
        # Optimization: convert WeChat 3-octet IPv4 prefix keywords (e.g. "101.226.211.") to IPv4 /24 CIDR
        m3 = THREE_OCTET_KW_RE.match(kw)
        if m3:
            a, b, c = (int(x) for x in m3.groups())
            if all(0 <= x <= 255 for x in (a, b, c)):
                return (0, f"{a}.{b}.{c}.0/24")
        # Optimization: promote full-domain keywords (e.g. "alkalimakersuite-pa.clients6.google.com", "cnki.net") to fast suffix rules
        if (FULL_DOMAIN_KW_RE.match(kw) or (kw.count(".") == 1 and "." in kw and kw.endswith((".net", ".com", ".cn", ".org")))) and DOMAIN_RE.match(kw):
            return (2, kw)
        return (3, kw)
    if rtype == 4:
        proc = val[:-4] if val.lower().endswith(".app") else val
        proc = proc.strip()
        if not proc or "*" in proc:
            return None
        if source_tag == "Direct-All" and proc.lower() in DIRECT_EXCLUDED_PROCESSES:
            return None
        return (4, proc)
    return None


def parse_arrs(text: str, source_tag: str) -> set[tuple[int, str]]:
    out: set[tuple[int, str]] = set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue
        if "," not in line:
            continue
        head, tail = line.split(",", 1)
        head = head.strip()
        if "=" in head or not head.isdigit():
            continue
        rtype = int(head)
        if rtype not in (0, 1, 2, 3, 4):
            continue
        norm = normalize_rule(rtype, tail, source_tag)
        if norm:
            out.add(norm)
    return out


def parse_surge(text: str, source_tag: str) -> set[tuple[int, str]]:
    out: set[tuple[int, str]] = set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("//") or line.startswith(";"):
            continue
        if line.startswith("["):
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 2:
            continue
        kind = parts[0].upper()
        val = parts[1]
        if kind in ("DOMAIN", "DOMAIN-SUFFIX"):
            norm = normalize_rule(2, val, source_tag)
        elif kind == "DOMAIN-KEYWORD":
            norm = normalize_rule(3, val, source_tag)
        elif kind == "IP-CIDR":
            norm = normalize_rule(0, val, source_tag)
        elif kind in ("IP-CIDR6", "IP6-CIDR"):
            norm = normalize_rule(1, val, source_tag)
        elif kind == "PROCESS-NAME":
            norm = normalize_rule(4, val, source_tag)
        else:
            continue
        if norm:
            out.add(norm)
    return out


def parse_v2ray(text: str, source_tag: str) -> set[tuple[int, str]]:
    out: set[tuple[int, str]] = set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        line = line.split("#", 1)[0].split("@", 1)[0].strip()
        if not line or line.startswith("regexp:") or line.startswith("keyword:") or line.startswith("include:"):
            continue
        if line.startswith("full:"):
            line = line[5:]
        elif line.startswith("domain:"):
            line = line[7:]
        norm = normalize_rule(2, line, source_tag)
        if norm:
            out.add(norm)
    return out


def parse_amod_reject_rules(text: str) -> set[tuple[int, str]]:
    """Extract only [Routing] blocks with routing = 2 (REJECT) from an Anywhere .amod module."""
    out: set[tuple[int, str]] = set()
    in_routing = False
    is_reject = False
    buf: list[str] = []

    def flush() -> None:
        if is_reject:
            for item in buf:
                head, tail = item.split(",", 1)
                norm = normalize_rule(int(head.strip()), tail, "Reject-All")
                if norm:
                    out.add(norm)

    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue
        if line.startswith("[") and line.endswith("]"):
            if in_routing:
                flush()
            in_routing = (line.lower() == "[routing]")
            is_reject = False
            buf = []
            continue
        if not in_routing:
            continue
        if "=" in line and ("," not in line or line.index("=") < line.index(",")):
            k, v = (x.strip().lower() for x in line.split("=", 1))
            if k == "routing":
                is_reject = (v == "2")
        elif "," in line:
            head = line.split(",", 1)[0].strip()
            if head in ("0", "1", "2", "3", "4"):
                buf.append(line)
    if in_routing:
        flush()
    return out


def load_custom(filename: str, source_tag: str) -> set[tuple[int, str]]:
    # Fail loudly: silently treating a renamed/missing custom list as empty
    # would drop hand-curated rules without any signal.
    path = CUSTOM_DIR / filename
    if not path.exists():
        raise RuntimeError(f"Custom list missing: {path}")
    return parse_arrs(path.read_text(encoding="utf-8-sig"), source_tag)


def is_suffix_covered(domain: str, suffix_set: set[str]) -> bool:
    parts = domain.split(".")
    for i in range(len(parts)):
        if ".".join(parts[i:]) in suffix_set:
            return True
    return False


def safe_prune_suffixes(target: set[tuple[int, str]], opposing_suffixes: set[str]) -> tuple[set[tuple[int, str]], int]:
    """Remove domain suffix d iff a strict ancestor p is in target and no opposing suffix lies in (p, d]."""
    own_suffixes = {v for t, v in target if t == 2}
    drop: set[tuple[int, str]] = set()
    for d in own_suffixes:
        parts = d.split(".")
        for i in range(1, len(parts)):
            parent = ".".join(parts[i:])
            if parent in own_suffixes:
                blocked = any(".".join(parts[j:]) in opposing_suffixes for j in range(0, i))
                if not blocked:
                    drop.add((2, d))
                    break
    return target - drop, len(drop)


def safe_collapse_cidrs(
    target: set[tuple[int, str]],
    opposing_v4: list[ipaddress.IPv4Network],
    opposing_v6: list[ipaddress.IPv6Network],
) -> tuple[set[tuple[int, str]], int]:
    """Collapse contiguous/overlapping CIDRs unless merged supernet would swallow an opposing subnet."""
    non_ip = {r for r in target if r[0] not in (0, 1)}
    removed = 0
    result = set(non_ip)

    for rtype, opp_list, cls in ((0, opposing_v4, ipaddress.IPv4Network), (1, opposing_v6, ipaddress.IPv6Network)):
        nets = [cls(v, strict=False) for t, v in target if t == rtype]
        if not nets:
            continue
        collapsed = list(ipaddress.collapse_addresses(nets))
        # Interval index over opposing nets so each collapsed supernet is
        # checked in O(log n) instead of scanning every opposing subnet
        # (was O(collapsed x opposing), the build's main quadratic term).
        opp_sorted = sorted(opp_list, key=lambda n: int(n.network_address))
        opp_starts = [int(n.network_address) for n in opp_sorted]
        nets_by_start = sorted(set(nets), key=lambda n: int(n.network_address))
        net_starts = [int(n.network_address) for n in nets_by_start]

        def _inside(sorted_nets: list, starts: list[int], cnet) -> list:
            lo = bisect.bisect_left(starts, int(cnet.network_address))
            hi = bisect.bisect_right(starts, int(cnet.broadcast_address))
            return [n for n in sorted_nets[lo:hi] if n.subnet_of(cnet)]

        # Verify safety: for any collapsed supernet that overlaps an opposing subnet, fall back to original nets inside it.
        safe_out: list = []
        for cnet in collapsed:
            if _inside(opp_sorted, opp_starts, cnet):
                safe_out.extend(_inside(nets_by_start, net_starts, cnet))
            else:
                safe_out.append(cnet)
        dedup_out = set(safe_out)
        removed += len(nets) - len(dedup_out)
        for n in dedup_out:
            result.add((rtype, str(n)))
    return result, removed


def load_icon_b64(key: str, variant: str) -> str:
    p = ICONS_DIR / f"{key}-{variant}.png"
    if not p.exists():
        raise RuntimeError(f"Icon missing: {p}")
    return base64.b64encode(p.read_bytes()).decode("ascii")


def estimate_zpayload_bytes(key: str, rules: list[tuple[int, str]], icon_light_b64: str = "", icon_dark_b64: str = "") -> int:
    obj: dict[str, object] = {
        "id": "00000000-0000-4000-8000-000000000000",
        "name": SET_META[key]["name"],
        "rules": [{"type": t, "value": v} for t, v in rules],
        "subscriptionURL": RAW_BASE + f"{key}.arrs",
        "updatedAt": 0,
    }
    if icon_light_b64:
        obj["iconLight"] = icon_light_b64
    if icon_dark_b64:
        obj["iconDark"] = icon_dark_b64
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) + 1


def sort_rules(rules: Iterable[tuple[int, str]]) -> list[tuple[int, str]]:
    def key_fn(item: tuple[int, str]) -> tuple:
        t, v = item
        if t == 0:
            net = ipaddress.IPv4Network(v, strict=False)
            return (0, int(net.network_address), net.prefixlen, v)
        if t == 1:
            net = ipaddress.IPv6Network(v, strict=False)
            return (1, int(net.network_address), net.prefixlen, v)
        if t == 2:
            return (2, v.count("."), v)
        if t == 3:
            return (3, v)
        return (4, v.lower(), v)

    return sorted(set(rules), key=key_fn)


TIER2_ORDER = ["AI-Suite", "Drive-Suite", "Pinned-Proxy", "Reject-All", "Direct-All"]
TIER3_ORDER = ["Global-Proxy"]
POLICY_OF = {
    "AI-Suite": "PINNED_AI",
    "Drive-Suite": "PINNED_DRIVE",
    "Pinned-Proxy": "PINNED_MAIN",
    "Reject-All": "REJECT",
    "Direct-All": "DIRECT",
    "Global-Proxy": "DEFAULT_PROXY",
}


def build_match_index(sets: dict[str, set[tuple[int, str]]]) -> dict:
    """Precompute per-set lookup structures once for the whole self-test.

    The previous simulator rebuilt each set's suffix set and linearly scanned
    every keyword/CIDR for every test case (~70 cases x 22k rules).
    """
    index = {}
    for sname, rules in sets.items():
        index[sname] = {
            "suffixes": {v for t, v in rules if t == 2},
            "keywords": [v for t, v in rules if t == 3],
            "processes": {v.lower() for t, v in rules if t == 4},
            0: [ipaddress.IPv4Network(v, strict=False) for t, v in rules if t == 0],
            1: [ipaddress.IPv6Network(v, strict=False) for t, v in rules if t == 1],
        }
    return index


def simulate_match(
    sets: dict[str, set[tuple[int, str]]],
    domain: Optional[str] = None,
    ip: Optional[str] = None,
    process: Optional[str] = None,
    index: Optional[dict] = None,
) -> tuple[Optional[str], str]:
    """Equivalent Python simulator for Anywhere 3.1 TieredRouteMatcher + action(forProcess:)."""
    if index is None:
        index = build_match_index(sets)

    # Process match overrides and pins in Tier 2 -> Tier 3
    if process:
        pl = process.lower()
        for tier_list in (TIER2_ORDER, TIER3_ORDER):
            for sname in tier_list:
                if pl in index[sname]["processes"]:
                    return sname, POLICY_OF[sname]

    if domain:
        dl = domain.lower().strip(".")
        parts = dl.split(".")
        for tier_list in (TIER2_ORDER, TIER3_ORDER):
            # 1) Deepest suffix match across tier
            best_len = -1
            best_set = None
            for sname in tier_list:
                suffixes = index[sname]["suffixes"]
                for i in range(len(parts)):
                    cand = ".".join(parts[i:])
                    if cand in suffixes and len(cand) > best_len:
                        best_len = len(cand)
                        best_set = sname
            if best_set:
                return best_set, POLICY_OF[best_set]
            # 2) Longest keyword match across tier
            best_kw_len = -1
            best_kw_set = None
            for sname in tier_list:
                for v in index[sname]["keywords"]:
                    if v in dl and len(v) > best_kw_len:
                        best_kw_len = len(v)
                        best_kw_set = sname
            if best_kw_set:
                return best_kw_set, POLICY_OF[best_kw_set]

    if ip:
        addr = ipaddress.ip_address(ip)
        rtype = 0 if addr.version == 4 else 1
        for tier_list in (TIER2_ORDER, TIER3_ORDER):
            best_prefix = -1
            best_set = None
            for sname in tier_list:
                for net in index[sname][rtype]:
                    if addr in net and net.prefixlen > best_prefix:
                        best_prefix = net.prefixlen
                        best_set = sname
            if best_set:
                return best_set, POLICY_OF[best_set]

    return None, "FALLBACK"


def run_self_tests(sets: dict[str, set[tuple[int, str]]]) -> None:
    # 1. Exact-key disjointness across all Tier 2 sets
    t2_keys = ["AI-Suite", "Drive-Suite", "Pinned-Proxy", "Reject-All", "Direct-All"]
    for i in range(len(t2_keys)):
        for j in range(i + 1, len(t2_keys)):
            a, b = t2_keys[i], t2_keys[j]
            overlap = sets[a] & sets[b]
            if overlap:
                raise AssertionError(f"Tier-2 exact overlap between {a} and {b}: {list(overlap)[:10]}")

    # 2. Functional regression test suite
    cases = [
        # AI · 专线
        ({"domain": "chatgpt.com"}, "AI-Suite", "PINNED_AI"),
        ({"domain": "sora.com"}, "AI-Suite", "PINNED_AI"),
        ({"domain": "claude.ai"}, "AI-Suite", "PINNED_AI"),
        ({"domain": "claude.com"}, "AI-Suite", "PINNED_AI"),
        ({"domain": "claudeusercontent.com"}, "AI-Suite", "PINNED_AI"),
        ({"domain": "modelcontextprotocol.io"}, "AI-Suite", "PINNED_AI"),
        ({"domain": "gemini.google.com"}, "AI-Suite", "PINNED_AI"),
        ({"domain": "clientservices.googleapis.com"}, "AI-Suite", "PINNED_AI"),
        ({"domain": "alkalimakersuite-pa.clients6.google.com"}, "AI-Suite", "PINNED_AI"),
        ({"domain": "grok.com"}, "AI-Suite", "PINNED_AI"),
        ({"domain": "ai.meta.com"}, "AI-Suite", "PINNED_AI"),
        ({"domain": "instagram.com"}, "AI-Suite", "PINNED_AI"),
        ({"domain": "manus.im"}, "AI-Suite", "PINNED_AI"),
        ({"process": "Antigravity"}, "AI-Suite", "PINNED_AI"),
        ({"domain": "api.anthropic.com", "process": "claude"}, "AI-Suite", "PINNED_AI"),
        ({"process": "Muse"}, "AI-Suite", "PINNED_AI"),
        # 网盘 · Google Drive
        ({"domain": "drive.google.com"}, "Drive-Suite", "PINNED_DRIVE"),
        ({"domain": "docs.google.com"}, "Drive-Suite", "PINNED_DRIVE"),
        ({"process": "Google Drive"}, "Drive-Suite", "PINNED_DRIVE"),
        # 主力 · 固定
        ({"domain": "github.com"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "api.github.com"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "notion.so"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"process": "Notion"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "apple.news"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "books.itunes.apple.com"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "z-library.sk"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"process": "Z-Library"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "singlelogin.re"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "z-lib.gd"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "zlibcdn.com"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "1lib.sk"}, "Pinned-Proxy", "PINNED_MAIN"),
        # MacOverseas (Mac解锁助手) 外区解锁联动（方案 A）
        ({"domain": "ls.apple.com"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "gspe1-ssl.ls.apple.com"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "gspe21-ssl.ls.apple.com"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "gspe19-cn-ssl.ls.apple.com"}, "Direct-All", "DIRECT"),
        ({"domain": "news-todayconfig-edge.apple.com"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "news.apple.com"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "guzzoni.apple.com"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "smoot.apple.com"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "guzzoni.smoot.apple.com"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "siri.apple.com"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "cp4.cloudflare.com"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "apple-relay.cloudflare.com"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "apple-relay.fastly-edge.com"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "apple-relay.mask.apple-dns.net"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "mask.icloud.com"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "mask-h2.icloud.com"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "mask-api.fe.apple-dns.net"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "books.apple.com"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "podcasts.apple.com"}, "Pinned-Proxy", "PINNED_MAIN"),
        ({"domain": "gateway.icloud.com"}, "Direct-All", "DIRECT"),
        ({"domain": "updates.cdn-apple.com"}, "Direct-All", "DIRECT"),
        ({"domain": "example.apple-dns.net"}, "Direct-All", "DIRECT"),
        # 拦截 · 净化（含此前被 Geosite_CN/ChinaIP 洗白的模块拦截规则）
        ({"domain": "httpdns.alicdn.com"}, "Reject-All", "REJECT"),
        ({"domain": "httpdns.baidu.com"}, "Reject-All", "REJECT"),
        ({"domain": "dns.weixin.qq.com"}, "Reject-All", "REJECT"),
        ({"ip": "203.107.1.33"}, "Reject-All", "REJECT"),
        ({"domain": "e.qq.com"}, "Reject-All", "REJECT"),
        ({"domain": "gdt.qq.com"}, "Reject-All", "REJECT"),
        ({"domain": "jzt.jd.com"}, "Reject-All", "REJECT"),
        ({"domain": "ad.12306.cn"}, "Reject-All", "REJECT"),
        ({"domain": "p2cdn.com"}, "Reject-All", "REJECT"),
        ({"domain": "mcdn.bilivideo.com"}, "Reject-All", "REJECT"),
        # 直连 · 国内与学术 + 防误杀白名单
        ({"domain": "www.gov.cn"}, "Direct-All", "DIRECT"),
        ({"domain": "ehall.yibinu.edu.cn"}, "Direct-All", "DIRECT"),
        ({"domain": "mail.yibinu.edu.cn"}, "Direct-All", "DIRECT"),
        ({"domain": "res.wisedu.com"}, "Direct-All", "DIRECT"),
        ({"domain": "entryhz.qiye.163.com"}, "Direct-All", "DIRECT"),
        ({"domain": "ybxyb.ihwrm.com"}, "Direct-All", "DIRECT"),
        ({"domain": "www.pkulaw.com"}, "Direct-All", "DIRECT"),
        ({"domain": "www.pkulaw.cn"}, "Direct-All", "DIRECT"),
        ({"domain": "www.faxin.cn"}, "Direct-All", "DIRECT"),
        ({"domain": "www.ncpssd.org"}, "Direct-All", "DIRECT"),
        ({"domain": "www.cnki.net"}, "Direct-All", "DIRECT"),
        ({"domain": "www.apple.com"}, "Direct-All", "DIRECT"),
        ({"domain": "apps.apple.com"}, "Direct-All", "DIRECT"),
        ({"domain": "cdn-apple.com"}, "Direct-All", "DIRECT"),
        ({"domain": "www.marginnote.com"}, "Direct-All", "DIRECT"),
        ({"domain": "mineru.net"}, "Direct-All", "DIRECT"),
        ({"domain": "openxlab.org.cn"}, "Direct-All", "DIRECT"),
        ({"domain": "wetype.weixin.qq.com"}, "Direct-All", "DIRECT"),
        ({"domain": "apd-pcdnwxlogin.teg.tencent-cloud.net"}, "Direct-All", "DIRECT"),
        ({"domain": "wup.imtt.qq.com"}, "Direct-All", "DIRECT"),
        ({"domain": "vi.l.qq.com"}, "Direct-All", "DIRECT"),
        ({"domain": "cdn.bootcdn.net"}, "Direct-All", "DIRECT"),
        ({"domain": "feishu.cn"}, "Direct-All", "DIRECT"),
        ({"domain": "api.deepseek.com"}, "Direct-All", "DIRECT"),
        ({"domain": "llm-sc2pmuqmt6mspt5x.cn-beijing.maas.aliyuncs.com", "process": "claude"}, "Direct-All", "DIRECT"),
        ({"domain": "dashscope.aliyuncs.com", "process": "claude"}, "Direct-All", "DIRECT"),
        ({"domain": "api.deepseek.com", "process": "claude"}, "Direct-All", "DIRECT"),
        ({"domain": "flomoapp.com"}, "Direct-All", "DIRECT"),
        ({"process": "RustDesk"}, "Direct-All", "DIRECT"),
        ({"process": "Feishu"}, "Direct-All", "DIRECT"),
        # 代理 · 国际补充 (Tier 3)
        ({"domain": "hotmail.com"}, "Global-Proxy", "DEFAULT_PROXY"),
        ({"domain": "zotero.org"}, "Global-Proxy", "DEFAULT_PROXY"),
        ({"domain": "immersivetranslate.com"}, "Global-Proxy", "DEFAULT_PROXY"),
        ({"domain": "scholar.google.com"}, "Global-Proxy", "DEFAULT_PROXY"),
        ({"domain": "annas-archive.org"}, "Global-Proxy", "DEFAULT_PROXY"),
        ({"process": "Telegram"}, "Global-Proxy", "DEFAULT_PROXY"),
        ({"ip": "2001:b28:f23c::1"}, "Global-Proxy", "DEFAULT_PROXY"),
    ]

    # 3. Pure-memory guard invariants (UTF-8 BOM stripping & allowlist subdomain protection)
    bom_arrs = parse_arrs(b"\xef\xbb\xbf2, example.com\n".decode("utf-8-sig"), "Direct-All")
    if bom_arrs != {(2, "example.com")}:
        raise AssertionError(f"UTF-8 BOM stripping failed for arrs parser: {bom_arrs}")
    bom_v2ray = parse_v2ray(b"\xef\xbb\xbfdomain:example.org\n".decode("utf-8-sig"), "Direct-All")
    if bom_v2ray != {(2, "example.org")}:
        raise AssertionError(f"UTF-8 BOM stripping failed for v2ray parser: {bom_v2ray}")
    allow_sfx = {v for t, v in load_custom("reject-allowlist.list", "Direct-All") if t == 2}
    leaked_subs = [v for t, v in sets["Reject-All"] if t == 2 and is_suffix_covered(v, allow_sfx)]
    if leaked_subs:
        raise AssertionError(f"Reject-All contains allowlisted domains/subdomains: {leaked_subs[:10]}")

    index = build_match_index(sets)
    failures = []
    for query, exp_set, exp_pol in cases:
        got_set, got_pol = simulate_match(sets, index=index, **query)
        if got_set != exp_set or got_pol != exp_pol:
            failures.append(f"  FAIL {query}: expected ({exp_set}, {exp_pol}), got ({got_set}, {got_pol})")
    if failures:
        raise AssertionError("Self-test failed:\n" + "\n".join(failures))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="Run conflict & routing equivalence tests")
    parser.add_argument(
        "--allow-large-shrink",
        action="store_true",
        help="Permit a rule set to shrink >25%% vs the committed stats.json "
             "(only for intentional upstream removals; default fails safe and keeps old rules live)",
    )
    args = parser.parse_args()

    print("==> Fetching upstream sources (parallel)...")
    raw_sets: dict[str, set[tuple[int, str]]] = {k: set() for k in UPSTREAM_SOURCES}
    fetch_stats: dict[str, int] = {}

    tasks: list[tuple[str, str, str]] = []
    for key, sources in UPSTREAM_SOURCES.items():
        for kind, url in sources:
            tasks.append((key, kind, url))
    for murl in ACTIVE_REJECT_MODULES:
        tasks.append(("Reject-All", "amod", murl))

    def _fetch_one(item: tuple[str, str, str]) -> tuple[str, str, str, set[tuple[int, str]]]:
        key, kind, url = item
        text = fetch_text(url)
        if kind == "arrs":
            parsed = parse_arrs(text, key)
        elif kind == "surge":
            parsed = parse_surge(text, key)
        elif kind == "v2ray":
            parsed = parse_v2ray(text, key)
        elif kind == "amod":
            parsed = parse_amod_reject_rules(text)
        else:
            raise ValueError(f"Unknown source kind: {kind}")
        return key, kind, url, parsed

    # Fetch everything, aggregating failures instead of dying on the first
    # one: a single run should report every broken upstream at once. Any
    # failure still fails the whole build — publishing a partial rule set
    # would silently change routing semantics, while failing keeps the
    # previously committed rules live.
    failures: list[str] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        future_map = {pool.submit(_fetch_one, item): item for item in tasks}
        for fut in concurrent.futures.as_completed(future_map):
            key, kind, url = future_map[fut]
            try:
                _, _, _, parsed = fut.result()
            except Exception as exc:  # noqa: BLE001 - aggregated and re-raised below
                failures.append(f"[{key}] {url}: {exc}")
                continue
            if not parsed:
                # HTTP 200 with an empty/garbage body (CDN error page, upstream
                # truncation) must not silently shrink a rule set.
                failures.append(f"[{key}] {url}: parsed 0 rules (empty or unrecognised upstream body)")
                continue
            print(f"  [{key:12s}] {kind:5s} {len(parsed):6d} rules <- {url.split('/')[-1]}")
            raw_sets[key].update(parsed)
    if failures:
        raise RuntimeError(
            f"{len(failures)}/{len(tasks)} upstream sources failed; refusing to publish partial rules:\n  "
            + "\n  ".join(sorted(failures))
        )

    # Load custom lists
    custom_ai = load_custom("ai-suite.list", "AI-Suite")
    custom_drive = load_custom("drive-suite.list", "Drive-Suite")
    custom_pinned = load_custom("pinned-proxy.list", "Pinned-Proxy")
    custom_reject = load_custom("reject-all.list", "Reject-All")
    reject_allowlist = load_custom("reject-allowlist.list", "Direct-All")
    custom_direct = load_custom("direct-all.list", "Direct-All")
    custom_global = load_custom("global-proxy.list", "Global-Proxy")

    raw_sets["AI-Suite"].update(custom_ai)
    raw_sets["Drive-Suite"].update(custom_drive)
    raw_sets["Pinned-Proxy"].update(custom_pinned)
    raw_sets["Reject-All"].update(custom_reject)
    raw_sets["Direct-All"].update(custom_direct)
    raw_sets["Direct-All"].update(reject_allowlist)  # ensure allowlisted domains explicitly stay DIRECT
    raw_sets["Global-Proxy"].update(custom_global)

    # Also record pre-dedup raw counts
    for k in raw_sets:
        fetch_stats[k] = len(raw_sets[k])

    # Explicit curation filters
    raw_sets["AI-Suite"] -= AI_EXCLUDED
    raw_sets["Pinned-Proxy"] -= PINNED_EXCLUDED
    raw_sets["Direct-All"].discard((2, "apple.news"))
    # Ensure Scholar/Global-Proxy never hijacks .cn or .edu.cn domains
    raw_sets["Global-Proxy"] = {
        r for r in raw_sets["Global-Proxy"]
        if not (r[0] == 2 and (r[1] == "cn" or r[1].endswith(".cn")))
    }

    # Drop overly short risky keywords (< 5 chars) from Reject-All
    raw_sets["Reject-All"] = {
        r for r in raw_sets["Reject-All"]
        if not (r[0] == 3 and len(r[1]) < 5)
    }

    # Remove allowlist from Reject-All (protects WeChat login, Tencent Video, BootCDN, MinerU)
    # Use suffix coverage so deeper subdomains (e.g. cdn.bootcdn.net) cannot
    # beat Direct-All's parent allowlist suffix in Tier 2 longest-match.
    allow_suffixes = {v for t, v in reject_allowlist if t == 2}
    raw_sets["Reject-All"] -= reject_allowlist
    raw_sets["Reject-All"] = {
        r for r in raw_sets["Reject-All"]
        if not (r[0] == 2 and is_suffix_covered(r[1], allow_suffixes))
    }

    # Pass 1: Apple exact-direct whitelist priority over Pinned-Proxy (except apple.news)
    apple_direct_keys = {
        r for r in custom_direct
        if r[0] == 2 and r[1] != "apple.news"
    }
    raw_sets["Pinned-Proxy"] -= apple_direct_keys

    # Pass 2: Strict Tier-2 exact-key disjointness
    # Precedence: AI-Suite > Drive-Suite > Pinned-Proxy > Reject-All > Direct-All
    # (Then Tier 3 Global-Proxy excludes exact duplicates already handled in Tier 2)
    priority_order = ["AI-Suite", "Drive-Suite", "Pinned-Proxy", "Reject-All", "Direct-All", "Global-Proxy"]
    claimed: set[tuple[int, str]] = set()
    disjoint_sets: dict[str, set[tuple[int, str]]] = {}
    conflict_removed: dict[str, int] = {}
    for k in priority_order:
        before = len(raw_sets[k])
        kept = raw_sets[k] - claimed
        disjoint_sets[k] = kept
        conflict_removed[k] = before - len(kept)
        claimed.update(kept)

    # Pass 3 & 4: Mathematically safe Trie suffix subsumption & Patricia CIDR collapse
    # Note: Global-Proxy (Tier 3) is pruned only against itself; Tier-2 sets are pruned against all other Tier-2 sets.
    tier2_keys = ["AI-Suite", "Drive-Suite", "Pinned-Proxy", "Reject-All", "Direct-All"]
    optimized_sets: dict[str, set[tuple[int, str]]] = {}
    pruned_suffix_counts: dict[str, int] = {}
    collapsed_cidr_counts: dict[str, int] = {}

    for k in tier2_keys:
        others = set().union(*(disjoint_sets[o] for o in tier2_keys if o != k))
        opp_suffixes = {v for t, v in others if t == 2}
        opp_v4 = [ipaddress.IPv4Network(v, strict=False) for t, v in others if t == 0]
        opp_v6 = [ipaddress.IPv6Network(v, strict=False) for t, v in others if t == 1]

        s1, p_suf = safe_prune_suffixes(disjoint_sets[k], opp_suffixes)
        s2, p_ip = safe_collapse_cidrs(s1, opp_v4, opp_v6)
        optimized_sets[k] = s2
        pruned_suffix_counts[k] = p_suf
        collapsed_cidr_counts[k] = p_ip

    # Tier 3 Global-Proxy
    s1, p_suf = safe_prune_suffixes(disjoint_sets["Global-Proxy"], set())
    s2, p_ip = safe_collapse_cidrs(s1, [], [])
    optimized_sets["Global-Proxy"] = s2
    pruned_suffix_counts["Global-Proxy"] = p_suf
    collapsed_cidr_counts["Global-Proxy"] = p_ip

    # Pass 5: Self-test before writing anything
    if args.self_test:
        print("==> Running TieredRouteMatcher self-tests...")
        run_self_tests(optimized_sets)
        print("  Self-tests PASSED (0 Tier-2 overlaps, all routing assertions matched).")

    # Pass 6: Validate everything, then write outputs atomically.
    # (Previously each set was written as it was validated, so a late
    # failure left a half-updated rules/ directory behind.)
    RULES_DIR.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S +0800")
    stats = {"generated_at": generated_at, "cloudkit_hard_limit": CLOUDKIT_HARD_LIMIT, "cloudkit_safe_limit": CLOUDKIT_SAFE_LIMIT, "sets": {}}

    prev_final: dict[str, int] = {}
    prev_stats_path = RULES_DIR / "stats.json"
    if prev_stats_path.exists():
        try:
            prev = json.loads(prev_stats_path.read_text(encoding="utf-8"))
            prev_final = {k: int(v["final_rules"]) for k, v in prev.get("sets", {}).items()}
        except (ValueError, KeyError, TypeError):
            prev_final = {}

    pending_writes: list[tuple[pathlib.Path, str]] = []
    for k in priority_order:
        meta = SET_META[k]
        rules = sort_rules(optimized_sets[k])
        type_counts = dict(sorted(collections.Counter(str(t) for t, _ in rules).items()))
        icon_light_b64 = load_icon_b64(k, "light")
        icon_dark_b64 = load_icon_b64(k, "dark")
        est_bytes = estimate_zpayload_bytes(k, rules, icon_light_b64, icon_dark_b64)

        if not rules:
            raise RuntimeError(f"{k} produced 0 rules; refusing to publish an empty set")
        if len(rules) > MAX_RULE_COUNT:
            raise RuntimeError(f"{k} exceeds max rule count: {len(rules)} > {MAX_RULE_COUNT}")
        if est_bytes >= CLOUDKIT_SAFE_LIMIT:
            raise RuntimeError(
                f"{k} exceeds CloudKit safe payload limit: {est_bytes} >= {CLOUDKIT_SAFE_LIMIT} (hard limit {CLOUDKIT_HARD_LIMIT})"
            )
        # Shrink guard: a >25% drop vs the committed build almost always
        # means a broken/truncated upstream, not a legitimate removal.
        prev_n = prev_final.get(k)
        if prev_n and len(rules) < prev_n * 0.75 and not args.allow_large_shrink:
            raise RuntimeError(
                f"{k} shrank {prev_n} -> {len(rules)} rules (>25%); likely a broken upstream. "
                "Re-run with --allow-large-shrink if this removal is intentional."
            )

        out_path = RULES_DIR / f"{k}.arrs"
        header = [
            f"# NAME: {meta['name']}",
            f"# ID: {k}",
            "# GENERATED-FOR: Anywhere 3.1+ Routing Rule Set",
            f"# DESCRIPTION: {meta['description']}",
            f"# RULES: {len(rules)}",
            f"# EST-ZPAYLOAD-BYTES: {est_bytes}",
            f"# TYPES: {json.dumps(type_counts, sort_keys=True)}",
            "",
            f"name = {meta['name']}",
            f"routing = {meta['routing']}",
        ]
        if icon_light_b64:
            header.append(f"icon-light = {icon_light_b64}")
        if icon_dark_b64:
            header.append(f"icon-dark = {icon_dark_b64}")
        header.append("")
        body = [f"{t}, {v}" for t, v in rules]
        content = "\n".join(header + body) + "\n"
        pending_writes.append((out_path, content))

        stats["sets"][k] = {
            "name": meta["name"],
            "routing": meta["routing"],
            "raw_merged_count": fetch_stats[k],
            "conflict_dedup_removed": conflict_removed[k],
            "trie_suffix_pruned": pruned_suffix_counts[k],
            "cidr_collapsed": collapsed_cidr_counts[k],
            "final_rules": len(rules),
            "types": type_counts,
            "file_bytes": len(content.encode("utf-8")),
            "icon_light_bytes": len(base64.b64decode(icon_light_b64)) if icon_light_b64 else 0,
            "icon_dark_bytes": len(base64.b64decode(icon_dark_b64)) if icon_dark_b64 else 0,
            "est_zpayload_bytes": est_bytes,
            "cloudkit_headroom_bytes": CLOUDKIT_HARD_LIMIT - est_bytes,
        }
        print(
            f"  [OUT] {k:12s}.arrs | rules={len(rules):6d} | types={type_counts} | "
            f"est_zpayload={est_bytes:7d}B ({est_bytes/CLOUDKIT_HARD_LIMIT*100:4.1f}% of 900KB)"
        )

    pending_writes.append(
        (RULES_DIR / "stats.json", json.dumps(stats, ensure_ascii=False, indent=2) + "\n")
    )
    # All validation passed: write every output to its temp file first, then
    # swap them in together so an I/O failure mid-write cannot leave a mixed
    # set of old and new .arrs files or orphan .tmp leftovers.
    staged: list[tuple[pathlib.Path, pathlib.Path]] = []
    try:
        for out_path, content in pending_writes:
            tmp_path = out_path.with_suffix(out_path.suffix + ".tmp")
            tmp_path.write_text(content, encoding="utf-8")
            staged.append((tmp_path, out_path))
        for tmp_path, out_path in staged:
            os.replace(tmp_path, out_path)
    finally:
        for tmp_path, _ in staged:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
    print("==> Build completed successfully.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, AssertionError) as exc:
        print(f"BUILD FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
