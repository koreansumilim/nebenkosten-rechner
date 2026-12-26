#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Nebenblick — Nebenkostenabrechnung-Rechner (nebenkosten-rechner)
로컬 Playwright 전수 검증

실행 (프로젝트 루트 기준):
    python3 tests/verify.py
"""
import json
import os
import re
import socket
import subprocess
import sys
import time
from decimal import Decimal, ROUND_HALF_UP

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PREVIEWS = os.path.join(ROOT, "previews")
REPORT_PATH = os.path.join(HERE, "report.json")
TODAY = "2026-12-23"
DEPLOY_URL = "https://koreansumilim.github.io/nebenkosten-rechner/"
PROMO_URL = "https://standby76.gumroad.com/l/vermieter-paket-deutschland-2027"

BUNDLED_LIBS = "/workspace/.local/chromium-deps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(BUNDLED_LIBS):
    cur = os.environ.get("LD_LIBRARY_PATH", "")
    if BUNDLED_LIBS not in cur:
        os.environ["LD_LIBRARY_PATH"] = BUNDLED_LIBS + (":" + cur if cur else "")

from playwright.sync_api import sync_playwright  # noqa: E402

results = []


def check(cid, name, cond, detail=""):
    ok = bool(cond)
    results.append({"id": cid, "name": name, "ok": ok, "detail": str(detail)[:500]})
    print(f"[{'PASS' if ok else 'FAIL'}] {cid} — {name}" + (f" :: {detail}" if detail else ""))
    return ok


def N(s):
    return re.sub(r"\s+", " ", str(s).replace("\u00a0", " ").replace("\u202f", " ")).strip()


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close(); return port


def start_server():
    port = free_port()
    proc = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"], cwd=ROOT,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.time() + 10
    while time.time() < end:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return proc, f"http://127.0.0.1:{port}"
        time.sleep(0.1)
    raise RuntimeError("server did not start")


class ConsoleTracker:
    def __init__(self, base_origin):
        self.base_origin = base_origin
        self.console_errors = []; self.page_errors = []; self.external_requests = []; self.failed_requests = []

    def attach(self, page, label=""):
        def on_console(msg):
            if msg.type == "error":
                self.console_errors.append(f"{label}: {msg.text}")

        def on_pageerror(err):
            self.page_errors.append(f"{label}: {err}")

        def on_request(req):
            url = req.url
            if url.startswith("data:") or url.startswith("blob:"):
                return
            if not url.startswith(self.base_origin):
                (self.external_requests.append(f"{label}: {url}") if ("goatcounter" not in url and "gc.zgo.at" not in url) else None)

        def on_failed(req):
            if req.url.startswith("data:"):
                return
            self.failed_requests.append(f"{label}: {req.url}")

        page.on("console", on_console); page.on("pageerror", on_pageerror)
        page.on("request", on_request); page.on("requestfailed", on_failed)


def overflow_info(page):
    return page.evaluate("""() => {
        const de = document.documentElement; const win = window.innerWidth; const offenders = [];
        document.querySelectorAll('body *').forEach(el => {
            if (el.closest('.skip-link')) return;
            const cs = getComputedStyle(el);
            if (cs.display === 'none' || cs.visibility === 'hidden') return;
            let anc = el.parentElement, inScroll = false;
            while (anc && anc !== document.body) {
                const acs = getComputedStyle(anc);
                if (/(auto|scroll|hidden)/.test(acs.overflowX)) { inScroll = true; break; }
                anc = anc.parentElement;
            }
            if (inScroll) return;
            const r = el.getBoundingClientRect();
            if (r.width > 0 && (r.right > win + 1 || r.left < -1)) {
                offenders.push({tag: el.tagName, cls: el.className && String(el.className).slice(0, 60), left: Math.round(r.left), right: Math.round(r.right)});
            }
        });
        return {docScrollWidth: de.scrollWidth, innerWidth: win, offenders: offenders.slice(0, 8)};
    }""")


def text_overflow(page):
    return page.evaluate("""() => {
        const out = [];
        document.querySelectorAll('body *').forEach(el => {
            const cs = getComputedStyle(el);
            if (cs.display === 'none' || cs.visibility === 'hidden') return;
            if (/(auto|scroll|hidden)/.test(cs.overflowX)) return;
            if (el.scrollWidth > el.clientWidth + 2 && el.clientWidth > 0) {
                out.push({tag: el.tagName, cls: String(el.className || '').slice(0, 40), sw: el.scrollWidth, cw: el.clientWidth});
            }
        });
        return out.slice(0, 6);
    }""")


def no_overflow(page, label):
    o = overflow_info(page)
    check("overflow." + label, f"가로 스크롤 없음 ({label})",
          o["docScrollWidth"] <= o["innerWidth"] + 1 and not o["offenders"], o)


# ---------------- Independent Python reference ----------------
ITEM_IDS = ["grundsteuer", "wasser", "heizung", "muell", "reinigung", "strom", "versicherung", "garten"]
DEF_AMOUNTS = [1480, 1760, 3600, 980, 2100, 420, 520, 640]
DEF_KEYS = ["area", "area", "consumption", "persons", "area", "area", "area", "area"]
DEF_SHARES = [0, 0, 24, 0, 0, 0, 0, 0]


def ref_compute(mode="items", area_total=320, area_unit=68, p_total=12, p_unit=3,
                monthly=210, months=12, sum_total=11500, sum_key="area", sum_share=24,
                items=None):
    issues = []
    area_share = area_unit / area_total if area_total > 0 else 0
    person_share = p_unit / p_total if p_total > 0 else 0
    if area_total <= 0 or area_unit <= 0:
        issues.append("area")
    elif area_unit > area_total:
        issues.append("area-big")
    if mode == "sum":
        its = [dict(id="summe", amount=sum_total, key=sum_key, share=sum_share)]
    else:
        its = items or [dict(id=i, amount=a, key=k, share=s) for i, a, k, s in zip(ITEM_IDS, DEF_AMOUNTS, DEF_KEYS, DEF_SHARES)]
    if any(i["key"] == "persons" and i["amount"] > 0 for i in its):
        if p_total <= 0 or p_unit <= 0:
            issues.append("persons")
        elif p_unit > p_total:
            issues.append("persons-big")
    rows = []
    for it in its:
        if it["key"] == "consumption" and it["share"] > 100:
            issues.append("share")
        sh = area_share if it["key"] == "area" else (person_share if it["key"] == "persons" else it["share"] / 100.0)
        rows.append(it["amount"] * sh)
    total = sum(i["amount"] for i in its)
    unit = sum(rows)
    prepaid = monthly * months
    diff = prepaid - unit
    if issues:
        status = "invalid"
    elif diff >= 0:
        status = "guthaben"
    else:
        status = "nachzahlung"
    return {"status": status, "totalCosts": round(total, 2), "unitCosts": round(unit, 2),
            "prepaidTotal": round(prepaid, 2), "balance": round(abs(diff), 2), "diff": round(diff, 2),
            "rows": [round(x, 2) for x in rows], "issues": issues}


def r2(x):
    return float(Decimal(str(float(x))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def de_money(x):
    d = Decimal(str(r2(x))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    s = f"{d:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return s + " €"


def make_og_image(browser, path):
    html_tpl = """<!DOCTYPE html><html lang="de"><head><meta charset="utf-8"><style>
      *{box-sizing:border-box;margin:0;padding:0}
      body{width:1200px;height:630px;overflow:hidden;font-family:"Segoe UI","Liberation Sans",FreeSans,Arial,sans-serif;background:#FFF6EC;position:relative}
      .deco1{position:absolute;right:-90px;top:-90px;width:420px;height:420px;border-radius:50%;background:#FBE3D5}
      .deco2{position:absolute;left:-80px;bottom:-120px;width:340px;height:340px;border-radius:50%;background:#D8EEF0}
      .wrap{position:relative;width:100%;height:100%;padding:48px 64px;display:flex;flex-direction:column;justify-content:space-between}
      .brand{display:flex;align-items:center;gap:14px;font-weight:800;font-size:30px;color:#34251C}
      .mark{width:54px;height:54px;border-radius:14px;background:#C05F3A;display:flex;align-items:center;justify-content:center}
      .eyebrow{display:inline-block;margin-top:16px;padding:6px 14px;background:#FBE3D5;border:1px solid #F0C7B2;border-radius:999px;color:#9C4523;font-weight:800;font-size:15px;letter-spacing:1.2px;text-transform:uppercase}
      h1{font-weight:800;font-size:66px;line-height:1.02;letter-spacing:-2px;color:#34251C;margin-top:14px}
      h1 em{font-style:normal;color:#1F6F78}
      p.sub{margin-top:12px;font-size:21px;color:#6B5546;font-weight:600}
      .chips{display:flex;gap:10px;margin-top:16px;flex-wrap:wrap}
      .chips span{font-size:15px;font-weight:800;padding:6px 13px;border-radius:999px}
      .c1{background:#FBE3D5;color:#9C4523;border:1px solid #F0C7B2}
      .c2{background:#FFF3CE;color:#7A5A12;border:1px solid #EFD99B}
      .c3{background:#D8EEF0;color:#17575F;border:1px solid #B5DCE0}
      .receipt{position:absolute;right:64px;top:112px;width:330px;background:#FFFDF9;border:1px solid #EAD8C6;border-radius:20px;padding:20px;box-shadow:0 20px 40px -24px rgba(90,51,28,.4)}
      .rt{display:flex;justify-content:space-between;align-items:flex-start}
      .rt b{font-size:19px;color:#34251C}
      .rt small{display:block;font-size:11px;color:#6B5546;font-weight:600}
      .stamp{border:3px solid #B3402A;color:#B3402A;background:#FBE1DA;border-radius:7px;padding:5px 9px;font-weight:900;font-size:12px;letter-spacing:1px;transform:rotate(-5deg)}
      .kick{margin-top:16px;padding-top:12px;border-top:2px dashed #EAD8C6;font-size:12px;font-weight:800;color:#6B5546;text-transform:uppercase;letter-spacing:1px}
      .big{font-size:44px;font-weight:800;color:#B3402A;letter-spacing:-1px}
      .row{display:flex;justify-content:space-between;font-size:13px;color:#6B5546;padding:6px 0;border-bottom:1px dotted #EAD8C6}
      .row b{color:#34251C}
    </style></head><body>
    <div class="deco1"></div><div class="deco2"></div>
    <div class="wrap">
      <div>
        <div class="brand"><span class="mark"><svg width="32" height="32" viewBox="0 0 40 40" fill="none"><path d="M20 8 8 18.5h4.5V31h15V18.5H32z" fill="#FFF6EC"/><rect x="17" y="22" width="6" height="9" rx="1.5" fill="#1F6F78"/><rect x="12.5" y="18.5" width="4" height="4" rx="1" fill="#F6D889"/></svg></span>Nebenblick <span style="font-weight:600;font-size:18px;color:#8B7565">· von KJI Studio</span></div>
        <div class="eyebrow">BetrKV · HeizKV · § 556 BGB · 2026/2027</div>
        <h1 style="max-width:700px">Nebenkosten<br><em>selbst nachrechnen</em></h1>
        <p class="sub">Wohnfläche · Personen · Verbrauch → Nachzahlung oder Guthaben</p>
        <div class="chips"><span class="c1">Wohnfläche m²</span><span class="c2">Personen</span><span class="c3">HeizKV 50–70 %</span></div>
      </div>
    </div>
      <div class="receipt">
        <div class="rt"><div><b>Nebenblick</b><small>Abrechnung · 2026</small></div><span class="stamp">NACHZAHLUNG</span></div>
        <div class="kick">Voraussichtliche Nachzahlung</div>
        <div class="big">59,50 €</div>
        <div class="row"><span>Ihre Betriebskosten</span><b>2.579,50 €</b></div>
        <div class="row"><span>Vorauszahlungen</span><b>2.520,00 €</b></div>
      </div>
    </body></html>"""
    page = browser.new_page(viewport={"width": 1200, "height": 630}, device_scale_factor=1)
    page.set_content(html_tpl, wait_until="load")
    page.wait_for_timeout(200)
    page.screenshot(path=path)
    page.close()


def main():
    os.makedirs(PREVIEWS, exist_ok=True)
    proc, base = start_server()
    origin = base
    try:
        html = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
        cfg_src = open(os.path.join(ROOT, "config.js"), encoding="utf-8").read()
        app_src = open(os.path.join(ROOT, "app.js"), encoding="utf-8").read()
        css_src = open(os.path.join(ROOT, "styles.css"), encoding="utf-8").read()
        robots = open(os.path.join(ROOT, "robots.txt"), encoding="utf-8").read()
        sitemap = open(os.path.join(ROOT, "sitemap.xml"), encoding="utf-8").read()
        allsrc = html + cfg_src + app_src + css_src

        check("static.files", "핵심 파일 존재", all(os.path.exists(os.path.join(ROOT, f)) for f in
              ["index.html", "styles.css", "app.js", "config.js", "robots.txt", "sitemap.xml", ".nojekyll"]))
        check("seo.lang", "html lang=de", '<html lang="de">' in html)
        check("seo.title", "title에 Nebenkostenabrechnung·Betriebskosten·Vorauszahlung·Nachzahlung·Nebenblick",
              all(x in html for x in ["<title>", "Nebenkostenabrechnung", "Betriebskosten", "Vorauszahlung", "Nachzahlung", "Nebenblick"]))
        check("seo.description", "meta description 포함", 'name="description"' in html and "Nebenkosten-Rechner" in html and "Umlageschlüssel" in html)
        check("seo.keywords", "meta keywords 포함", 'name="keywords"' in html)
        check("seo.canonical", "canonical = 배포 URL", f'rel="canonical" href="{DEPLOY_URL}"' in html)
        check("seo.og", "OG title/description/url/image/type/locale de_DE", all(x in html for x in [
            'property="og:title"', 'property="og:description"', f'property="og:url" content="{DEPLOY_URL}"',
            f'property="og:image" content="{DEPLOY_URL}previews/og.png"', 'property="og:type" content="website"', 'property="og:locale" content="de_DE"']))
        check("seo.twitter", "twitter summary_large_image", 'name="twitter:card" content="summary_large_image"' in html and f'name="twitter:image" content="{DEPLOY_URL}previews/og.png"' in html)
        check("seo.verify_meta", "google-site-verification meta tag", '<meta name="google-site-verification" content="mgAqCzNkf-Hafx-MFRhesnmiX5JUXHTx2pTtI01GIb0" />' in html)
        check("seo.robots_txt", "robots.txt Allow + Sitemap", "Allow: /" in robots and "nebenkosten-rechner/sitemap.xml" in robots)
        check("seo.sitemap", "sitemap.xml loc + lastmod 2026-12-23", f"<loc>{DEPLOY_URL}</loc>" in sitemap and f"<lastmod>{TODAY}</lastmod>" in sitemap)
        check("rules.no_coupang", "쿠팡 문자열 0건", "coupang" not in allsrc.lower())
        check("rules.no_affiliate", "해외 제휴 링크(EverBee·ListingPull·via=sumi) 0건 — 최종 지시 반영",
              "everbee" not in allsrc.lower() and "listingpull" not in allsrc.lower() and "via=sumi" not in allsrc.lower())
        check("rules.brand", "브랜드 KJI Studio + 실명·개인 공방명 0건",
              "KJI Studio" in html and "KJI Studio" in cfg_src and all(x not in html for x in ["임총괄", "경자이", "atelierbloom", "sooml"]))
        bad = ["100 % genau", "100% genau", "rechtssicher", "gobd", "bußgeld", "rechtsverbindlich",
               "verbindliche berechnung", "garantierte abrechnung", "amtlich geprüft", "anerkannter rechner"]
        check("rules.no_forbidden", "금지 표현 0건", not any(w.lower() in (html + cfg_src + app_src).lower() for w in bad))
        text_only = re.sub(r"<script.*?</script>", " ", html, flags=re.S)
        text_only = re.sub(r"<style.*?</style>", " ", text_only, flags=re.S)
        text_only = re.sub(r"<[^>]+>", " ", text_only)
        du = re.findall(r"\b(du|dein|deine|deinem|deinen|deiner|deines|dir|dich)\b", text_only, flags=re.I)
        check("rules.sie_form", "Sie-체 전용 (du/dein/dir 0건)", len(du) == 0, du[:8])
        check("rules.official_links", "공식 출처 링크(§ 556 BGB·§ 2 BetrKV·§ 7 HeizKV·§ 5 HeizKV·§ 7 CO2KostAufG·Verbraucherzentrale) 포함",
              "gesetze-im-internet.de/bgb/__556.html" in html and "gesetze-im-internet.de/betrkv/__2.html" in html
              and "gesetze-im-internet.de/heizkostenv/__7.html" in html and "gesetze-im-internet.de/heizkostenv/__5.html" in html
              and "gesetze-im-internet.de/co2kostaufg/__7.html" in html and "verbraucherzentrale-energieberatung.de" in html)
        check("rules.disclaimer", "면책 문구(법률·세무 자문 아님·운영 참고용·공식 기관/전문가 확인) 포함",
              "Orientierung, keine Rechts- oder Steuerberatung" in html and "ersetzt keine Rechts-, Steuer- oder Mietberatung" in html
              and "Mieterverein, einem Anwalt oder Ihrer Steuerberatung" in html)
        check("rules.checked_date", "2026-12-23 확인·기준 법령 표기", "23. Dezember 2026" in html and "BetrKV" in html and "HeizKV" in html and "§ 556" in html)
        check("rules.betrkv17", "§ 2 BetrKV 17 Kostenarten 명시", "17" in html and "BetrKV" in html and "abschließender Katalog" in html)
        check("rules.heizkv", "HeizKV 50–70 %·15 % Kürzung·31.12.2026 명시",
              "50–70 %" in html and "15 %" in html and "31.12.2026" in html)

        blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        ld = [json.loads(b) for b in blocks]
        faq = next((x for x in ld if x.get("@type") == "FAQPage"), None)
        appld = next((x for x in ld if x.get("@type") == "WebApplication"), None)
        check("jsonld.faq_count", "JSON-LD FAQPage 10문항", faq is not None and len(faq["mainEntity"]) == 10, len(faq["mainEntity"]) if faq else 0)
        check("jsonld.webapp", "JSON-LD WebApplication (de · EUR · KJI Studio)",
              appld is not None and appld.get("url") == DEPLOY_URL and appld.get("inLanguage") == "de"
              and appld.get("publisher", {}).get("name") == "KJI Studio" and appld.get("offers", {}).get("priceCurrency") == "EUR")
        summaries = re.findall(r"<summary>(.*?)</summary>", html, re.S)
        answers = re.findall(r"<details>\s*<summary>.*?</summary>\s*<p>(.*?)</p>\s*</details>", html, re.S)
        norm = lambda s: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s)).strip()
        match = len(summaries) == 10 and len(answers) == 10
        for i, q in enumerate(faq["mainEntity"] if faq else []):
            if i >= len(summaries):
                match = False; break
            if norm(q["name"]) != norm(summaries[i]) or norm(q["acceptedAnswer"]["text"]) != norm(answers[i]):
                match = False
                check("jsonld.faq_match_" + str(i + 1), f"FAQ {i + 1} JSON-LD ↔ 화면 일치", False,
                      f"Q:{norm(q['name'])} vs {norm(summaries[i])}")
        check("jsonld.faq_match", "JSON-LD FAQ 10문항이 화면 summary/답변과 완전 일치", match)
        check("config.promo", "config: 2팀 Vermieter-Paket Deutschland 2027·€19·CTA 취지 문구",
              PROMO_URL in cfg_src and "Vermieter-Paket Deutschland 2027 (1–5 Einheiten)" in cfg_src and "19 €" in cfg_src
              and "1–5 Einheiten komplett verwalten: Mieteingänge, Anlage V, Fristenkalender & Übergabeprotokoll" in cfg_src)
        check("html.no_affiliate_slot", "affiliate 슬롯 자체 없음 (promo-slot만)", 'id="promo-slot"' in html and 'affiliate' not in html.lower())

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            ctx = browser.new_context(viewport={"width": 1280, "height": 900})
            page = ctx.new_page()
            tracker = ConsoleTracker(origin); tracker.attach(page, "desktop")
            page.goto(base + "/", wait_until="load")
            page.evaluate("() => { try { localStorage.clear(); } catch(e) {} }")
            page.goto(base + "/", wait_until="load")
            page.wait_for_timeout(350)

            T = lambda sel: N(page.inner_text(sel))

            # ---- default: 320/68 m², 12/3 Personen, 210 € × 12 → Nachzahlung 59,50 € ----
            check("ui.default_stamp", "기본: 스탬프 NACHZAHLUNG·data-status nachzahlung", T("#stamp") == "NACHZAHLUNG" and page.get_attribute("#stamp", "data-status") == "nachzahlung", T("#stamp"))
            check("ui.default_kicker", "기본: 제목 'Voraussichtliche Nachzahlung'", T("#result-kicker") == "Voraussichtliche Nachzahlung", T("#result-kicker"))
            check("ui.default_big", "기본: Nachzahlung 59,50 €", T("#result-big") == "59,50 €", T("#result-big"))
            check("ui.default_costs", "기본: Betriebskostenanteil 2.579,50 €", T("#result-costs") == "2.579,50 €", T("#result-costs"))
            check("ui.default_prepaid", "기본: Vorauszahlungen 2.520,00 € · 210,00 € × 12", T("#result-prepaid") == "2.520,00 €" and T("#result-prepaid-detail") == "210,00 € × 12", T("#result-prepaid") + " | " + T("#result-prepaid-detail"))
            check("ui.default_note", "기본: 안내문에 'über Ihren Vorauszahlungen'", "über Ihren Vorauszahlungen" in T("#result-note") and "2.579,50 €" in T("#result-note"), T("#result-note")[:120])
            check("ui.default_share", "기본: Gesamtanteil 22,43 % (2.579,50 € von 11.500,00 €)", T("#result-share") == "Ihr Anteil an den Gesamtkosten: 22,43 % (2.579,50 € von 11.500,00 €)", T("#result-share"))
            check("ui.default_share_preview", "기본: 미리보기 21,25 % · 25,00 %", T("#share-preview") == "Ihr Wohnflächenanteil: 21,25 % · Personenanteil: 25,00 %", T("#share-preview"))
            check("ui.default_items_total", "기본: Kostenarten-Summe 11.500,00 €", T("#items-total") == "11.500,00 €", T("#items-total"))
            check("ui.default_prepaid_total", "기본: Vorauszahlungen gesamt 2.520,00 €", T("#prepaid-total") == "2.520,00 €", T("#prepaid-total"))
            check("ui.default_foot", "기본: 표 합계 11.500,00 € / 2.579,50 €", T("#foot-total") == "11.500,00 €" and T("#foot-unit") == "2.579,50 €", T("#foot-total") + " | " + T("#foot-unit"))
            rows_n = page.eval_on_selector_all("#result-rows tr", "els => els.length")
            check("ui.default_rows", "기본: 내역표 8행", rows_n == 8, rows_n)
            check("ui.row_grundsteuer", "행 Grundsteuer: 1.480,00 € · Fläche · 314,50 €",
                  T("#row-grundsteuer .unit") == "314,50 €" and T("#row-grundsteuer .key") == "Fläche" and "1.480,00 €" in T("#row-grundsteuer"), T("#row-grundsteuer"))
            check("ui.row_heizung", "행 Heizung: Verbrauch 24 % · 864,00 €", T("#row-heizung .unit") == "864,00 €" and T("#row-heizung .key") == "Verbrauch 24 %", T("#row-heizung"))
            check("ui.row_muell", "행 Müll: Personen · 245,00 €", T("#row-muell .unit") == "245,00 €" and T("#row-muell .key") == "Personen", T("#row-muell"))
            check("ui.row_garten", "행 Garten: Fläche · 136,00 €", T("#row-garten .unit") == "136,00 €", T("#row-garten .unit"))
            check("ui.default_year", "기본: Abrechnungsjahr 2026", T("#jahr-label") == "2026" and page.input_value("#year") == "2026", T("#jahr-label"))
            check("ui.default_invalid_hidden", "기본: 오류 상자 숨김", page.is_hidden("#invalid-box"))
            check("ui.mode_items_visible", "기본: Kostenarten 블록 표시 · Summe 블록 숨김", page.is_visible("#items-block") and page.is_hidden("#sum-block"))
            check("ui.share_hidden", "기본: Heizung 외 Verbrauchsanteil 입력 숨김", page.is_hidden("#share-wrap-grundsteuer") and page.is_visible("#share-wrap-heizung"))

            # ---- Guthaben: Vorauszahlung 230 € ----
            page.fill("#prepaid-monthly", "230")
            page.wait_for_timeout(150)
            check("ui.guthaben_stamp", "Vorauszahlung 230 € → GUTHABEN", T("#stamp") == "GUTHABEN" and page.get_attribute("#stamp", "data-status") == "guthaben", T("#stamp"))
            check("ui.guthaben_big", "Guthaben 180,50 €", T("#result-big") == "180,50 €", T("#result-big"))
            check("ui.guthaben_kicker", "제목 'Voraussichtliches Guthaben'", T("#result-kicker") == "Voraussichtliches Guthaben", T("#result-kicker"))
            check("ui.guthaben_note", "안내문에 'höher als Ihr Anteil'", "höher als Ihr Anteil" in T("#result-note"), T("#result-note")[:100])
            check("ui.guthaben_prepaid", "Vorauszahlungen 2.760,00 €", T("#result-prepaid") == "2.760,00 €", T("#result-prepaid"))
            page.fill("#prepaid-monthly", "210")
            page.wait_for_timeout(120)

            # ---- Schlüssel ändern: Grundsteuer → Personen (1480×0,25 = 370) ----
            page.select_option("#key-grundsteuer", "persons")
            page.wait_for_timeout(150)
            check("ui.key_persons_row", "Grundsteuer → Personen: 370,00 €", T("#row-grundsteuer .unit") == "370,00 €" and T("#row-grundsteuer .key") == "Personen", T("#row-grundsteuer"))
            check("ui.key_persons_total", "Grundsteuer Personen: Nachzahlung 115,00 €", T("#result-big") == "115,00 €" and T("#result-costs") == "2.635,00 €", T("#result-big") + " | " + T("#result-costs"))
            # ---- → Verbrauch 20 % (1480×0,20 = 296) ----
            page.select_option("#key-grundsteuer", "consumption")
            page.wait_for_timeout(120)
            check("ui.key_share_visible", "Schlüssel Verbrauch → Anteil % 입력 표시", page.is_visible("#share-wrap-grundsteuer") and not page.is_disabled("#share-grundsteuer"))
            page.fill("#share-grundsteuer", "20")
            page.wait_for_timeout(150)
            check("ui.key_consumption_row", "Grundsteuer → Verbrauch 20 %: 296,00 €", T("#row-grundsteuer .unit") == "296,00 €" and T("#row-grundsteuer .key") == "Verbrauch 20 %", T("#row-grundsteuer"))
            check("ui.key_consumption_total", "Verbrauch 20 %: Nachzahlung 41,00 €", T("#result-big") == "41,00 €", T("#result-big"))
            page.select_option("#key-grundsteuer", "area")
            page.wait_for_timeout(120)

            # ---- Müll → Wohnfläche (980×0,2125 = 208,25) ----
            page.select_option("#key-muell", "area")
            page.wait_for_timeout(150)
            check("ui.muell_area", "Müll → Fläche: 208,25 € · Nachzahlung 22,75 €", T("#row-muell .unit") == "208,25 €" and T("#result-big") == "22,75 €", T("#row-muell .unit") + " | " + T("#result-big"))
            page.click("#reset-btn")
            page.wait_for_timeout(150)
            check("ui.reset", "Zurücksetzen → 기본값·Nachzahlung 59,50 €", page.input_value("#area-total") == "320" and page.input_value("#prepaid-monthly") == "210" and T("#result-big") == "59,50 €", T("#result-big"))

            # ---- Validierung ----
            page.fill("#area-unit", "400")
            page.wait_for_timeout(150)
            check("ui.invalid_area", "Wohnfläche > Gesamtfläche → PRÜFEN·오류 표시", T("#stamp") == "PRÜFEN" and page.get_attribute("#stamp", "data-status") == "invalid" and page.is_visible("#invalid-box") and "größer als die Gesamtwohnfläche" in T("#invalid-box"), T("#invalid-box"))
            check("ui.invalid_big", "오류 시 결과 '—'·내역표 비움", T("#result-big") == "—" and T("#foot-unit") == "—" and page.eval_on_selector_all("#result-rows tr", "els => els.length") == 0, T("#result-big"))
            page.fill("#area-unit", "68")
            page.fill("#persons-unit", "15")
            page.wait_for_timeout(150)
            check("ui.invalid_persons", "Personen 15 > 12 → PRÜFEN", T("#stamp") == "PRÜFEN" and "Personen in Ihrer Wohnung (15)" in T("#invalid-box"), T("#invalid-box"))
            page.fill("#persons-unit", "3")
            page.fill("#area-total", "0")
            page.wait_for_timeout(150)
            check("ui.invalid_zero", "Gesamtwohnfläche 0 → PRÜFEN", T("#stamp") == "PRÜFEN" and T("#result-big") == "—", T("#stamp"))
            page.fill("#area-total", "320")
            page.fill("#share-heizung", "150")
            page.wait_for_timeout(150)
            check("ui.invalid_share", "Verbrauchsanteil 150 % → PRÜFEN", T("#stamp") == "PRÜFEN" and "höchstens 100 %" in T("#invalid-box"), T("#invalid-box"))
            page.fill("#share-heizung", "24")
            page.wait_for_timeout(150)
            check("ui.valid_again", "오류 해소 → 다시 NACHZAHLUNG 59,50 €", T("#stamp") == "NACHZAHLUNG" and T("#result-big") == "59,50 €" and page.is_hidden("#invalid-box"), T("#result-big"))

            # ---- Summenmodus ----
            page.click("#mode-sum")
            page.wait_for_timeout(200)
            check("ui.sum_blocks", "Summenmodus: Kostenarten 숨김·Summe 표시", page.is_hidden("#items-block") and page.is_visible("#sum-block"))
            check("ui.sum_default", "Summe 11.500 € nach Fläche → Guthaben 76,25 €", T("#result-big") == "76,25 €" and T("#stamp") == "GUTHABEN" and T("#result-costs") == "2.443,75 €", T("#result-big") + " | " + T("#result-costs"))
            page.select_option("#sum-key", "consumption")
            page.wait_for_timeout(150)
            check("ui.sum_share_visible", "Summe → Verbrauch % 입력 표시", page.is_visible("#sum-share-wrap"))
            page.fill("#sum-share", "24")
            page.wait_for_timeout(150)
            check("ui.sum_consumption", "Summe nach Verbrauch 24 % → Nachzahlung 240,00 €", T("#result-big") == "240,00 €" and T("#stamp") == "NACHZAHLUNG" and T("#result-costs") == "2.760,00 €", T("#result-big") + " | " + T("#result-costs"))
            page.select_option("#sum-key", "persons")
            page.wait_for_timeout(150)
            check("ui.sum_persons", "Summe nach Personen (25 %) → Nachzahlung 355,00 €", T("#result-big") == "355,00 €" and T("#result-costs") == "2.875,00 €", T("#result-big"))
            check("ui.sum_row", "Summenmodus: 표 1행 'Betriebskosten gesamt'", page.eval_on_selector_all("#result-rows tr", "els => els.length") == 1 and "Betriebskosten gesamt" in T("#result-rows"), T("#result-rows")[:60])
            page.check("#mode-items")
            page.click("#reset-btn")
            page.wait_for_timeout(150)

            # ---- Jahr 2027 ----
            page.select_option("#year", "2027")
            page.wait_for_timeout(150)
            check("ui.year_2027", "Abrechnungsjahr 2027 라벨", T("#jahr-label") == "2027", T("#jahr-label"))
            page.select_option("#year", "2026")
            page.wait_for_timeout(100)

            # ---- JS vs Python model ----
            items_default = [dict(id=i, amount=a, key=k, share=s) for i, a, k, s in zip(ITEM_IDS, DEF_AMOUNTS, DEF_KEYS, DEF_SHARES)]
            scenarios = [
                dict(mode="items", area_total=320, area_unit=68, p_total=12, p_unit=3, monthly=210, months=12),
                dict(mode="items", area_total=320, area_unit=68, p_total=12, p_unit=3, monthly=230, months=12),
                dict(mode="items", area_total=400, area_unit=80, p_total=10, p_unit=2, monthly=200, months=12,
                     items=[dict(id=i, amount=1000, key="area", share=0) for i in ITEM_IDS]),
                dict(mode="items", area_total=400, area_unit=80, p_total=10, p_unit=2, monthly=200, months=12,
                     items=[dict(id=i, amount=1000, key="persons", share=0) for i in ITEM_IDS]),
                dict(mode="items", area_total=320, area_unit=68, p_total=12, p_unit=3, monthly=210, months=12,
                     items=[dict(id="heizung", amount=2000, key="consumption", share=100)]),
                dict(mode="items", area_total=320, area_unit=68, p_total=12, p_unit=3, monthly=0, months=12),
                dict(mode="sum", area_total=320, area_unit=68, p_total=12, p_unit=3, monthly=210, months=12, sum_total=11500, sum_key="area", sum_share=24),
                dict(mode="sum", area_total=320, area_unit=68, p_total=12, p_unit=3, monthly=210, months=12, sum_total=11500, sum_key="persons", sum_share=24),
                dict(mode="sum", area_total=320, area_unit=68, p_total=12, p_unit=3, monthly=210, months=12, sum_total=11500, sum_key="consumption", sum_share=30),
                dict(mode="items", area_total=320, area_unit=0, p_total=12, p_unit=3),      # invalid area
                dict(mode="items", area_total=400, area_unit=500, p_total=12, p_unit=3),   # invalid area big
                dict(mode="items", area_total=320, area_unit=68, p_total=12, p_unit=15),   # invalid persons
                dict(mode="items", area_total=320, area_unit=68, p_total=0, p_unit=0,
                     items=[dict(id=i, amount=500, key="area", share=0) for i in ITEM_IDS]),  # no persons needed
                dict(mode="items", area_total=320, area_unit=68, p_total=12, p_unit=3,
                     items=[dict(id="heizung", amount=2000, key="consumption", share=150)]),  # invalid share
                dict(mode="items", area_total=320, area_unit=68, p_total=12, p_unit=3,
                     items=[dict(id=i, amount=0, key="area", share=0) for i in ITEM_IDS]),    # all zero
            ]
            all_match = True
            for i, s in enumerate(scenarios):
                payload = {
                    "year": 2026, "mode": s["mode"], "areaTotal": s["area_total"], "areaUnit": s["area_unit"],
                    "personsTotal": s["p_total"], "personsUnit": s["p_unit"],
                    "prepaidMonthly": s.get("monthly", 210), "prepaidMonths": s.get("months", 12),
                    "sumTotal": s.get("sum_total", 11500), "sumKey": s.get("sum_key", "area"), "sumShare": s.get("sum_share", 24),
                    "items": s.get("items", items_default)
                }
                js = page.evaluate("(p) => window.NEBENBLICK.compute(p)", payload)
                py = ref_compute(**s)
                ok = (js["status"] == py["status"]
                      and abs(js["totalCosts"] - py["totalCosts"]) < 0.011
                      and abs(js["unitCosts"] - py["unitCosts"]) < 0.011
                      and abs(js["prepaidTotal"] - py["prepaidTotal"]) < 0.011
                      and abs(js["balance"] - py["balance"]) < 0.011
                      and len(js["rows"]) == len(py["rows"])
                      and all(abs(a["unit"] - b) < 0.011 for a, b in zip(js["rows"], py["rows"])))
                if not ok:
                    all_match = False
                    check(f"model.scenario_{i + 1}", f"시나리오 {i + 1} JS↔Python 일치", False, f"{s} js={js['status']}/{js['unitCosts']}/{js['balance']} py={py}")
            check("model.all_match", f"JS↔Python 독립모델 {len(scenarios)}시나리오 일치", all_match)

            # ---- URL query ----
            q = ("?y=2027&mo=items&at=400&au=80&pt=10&pu=2&pz=200&pn=12&st=11500&sk=area&ss=24"
                 "&c=1000,1000,1000,1000,1000,1000,1000,1000&k=area,area,area,area,area,area,area,area&s=0,0,0,0,0,0,0,0")
            page.goto(base + "/" + q, wait_until="load")
            page.wait_for_timeout(250)
            check("ui.query_applied", "URL 쿼리 복원: year 2027 · area 400/80 · prepaid 200 · 8×1000 €",
                  page.input_value("#year") == "2027" and page.input_value("#area-unit") == "80" and page.input_value("#prepaid-monthly") == "200"
                  and page.input_value("#cost-heizung") == "1000" and page.input_value("#key-heizung") == "area", page.input_value("#area-unit"))
            check("ui.query_result", "URL 쿼리 결과: Guthaben 800,00 € · 20,00 %", T("#result-big") == "800,00 €" and T("#stamp") == "GUTHABEN" and "20,00 %" in T("#share-preview"), T("#result-big") + " | " + T("#share-preview"))

            # ---- localStorage ----
            page.goto(base + "/", wait_until="load")
            page.evaluate("() => { try { localStorage.clear(); } catch(e) {} }")
            page.goto(base + "/", wait_until="load")
            page.wait_for_timeout(250)
            page.fill("#prepaid-monthly", "250")
            page.wait_for_timeout(150)
            ls = page.evaluate("() => { try { return JSON.parse(localStorage.getItem('nebenblick:v1')).prepaidMonthly; } catch(e) { return null; } }")
            check("ui.localstorage", "localStorage에 상태 저장 (prepaidMonthly 250)", ls == 250, ls)
            page.goto(base + "/", wait_until="load")
            page.wait_for_timeout(300)
            check("ui.localstorage_restore", "재방문 시 저장값 복원 (250 → Guthaben 420,50 €)", page.input_value("#prepaid-monthly") == "250" and T("#result-big") == "420,50 €" and T("#stamp") == "GUTHABEN", page.input_value("#prepaid-monthly") + " | " + T("#result-big"))
            page.evaluate("() => { try { localStorage.clear(); } catch(e) {} }")
            page.goto(base + "/", wait_until="load")
            page.wait_for_timeout(300)

            # ---- copy buttons ----
            page.click("#copy-link")
            page.wait_for_timeout(200)
            check("ui.copy_link_toast", "Link kopieren → 토스트", page.is_visible("#toast") and "Link kopiert" in T("#toast"), T("#toast"))
            page.click("#copy-result")
            page.wait_for_timeout(200)
            check("ui.copy_result_toast", "Ergebnis kopieren → 토스트", page.is_visible("#toast") and "Ergebnis kopiert" in T("#toast"), T("#toast"))

            # ---- promo card (only CTA) ----
            promo = page.evaluate("""() => { const a = document.getElementById('promo-card'); if (!a) return null; return {text: a.innerText.replace(/\\s+/g,' ').trim()}; }""")
            cta = page.get_attribute("#promo-cta", "href")
            rel = page.get_attribute("#promo-cta", "rel") or ""
            check("slot.promo_exists", "키트 CTA 카드 렌더링", promo is not None and "vermieter-paket deutschland 2027" in promo["text"].lower(), promo and promo["text"][:80])
            check("slot.promo_cta", "CTA 링크·rel·문구 (19 €)", cta == PROMO_URL and "noopener" in rel and "sponsored" in rel and "19 €" in N(page.inner_text("#promo-cta")), f"{cta} | {rel}")
            check("slot.promo_title", "CTA 취지 문구: 1–5 Einheiten komplett verwalten · Mieteingänge · Anlage V · Fristenkalender · Übergabeprotokoll",
                  all(x in N(promo["text"]) for x in ["1–5 Einheiten komplett verwalten", "Mieteingänge", "Anlage V", "Fristenkalender", "Übergabeprotokoll"]), N(promo["text"])[:170])
            check("slot.no_affiliate_dom", "페이지 내 제휴(EverBee) 요소 0건", page.evaluate("() => document.querySelectorAll('[id*=affiliate], [class*=affiliate]').length") == 0 and "everbee" not in page.content().lower())

            # ---- FAQ open ----
            page.eval_on_selector_all("#faq details", "els => els.forEach(e => e.open = true)")
            page.wait_for_timeout(100)
            fs = page.eval_on_selector_all("#faq details", "els => els.map(e => e.open && e.querySelector('p').getBoundingClientRect().height > 10)")
            check("ui.faq_all_open", "FAQ 10문항 모두 펼침·답변 표시", len(fs) == 10 and all(fs), len(fs))

            # ---- screenshots desktop ----
            page.goto(base + "/", wait_until="load")
            page.wait_for_timeout(300)
            page.screenshot(path=os.path.join(PREVIEWS, "landing.png"), full_page=False)
            page.screenshot(path=os.path.join(PREVIEWS, "landing_full.png"), full_page=True)
            page.locator("#ergebnis").screenshot(path=os.path.join(PREVIEWS, "result.png"))
            page.locator("#promo-card").screenshot(path=os.path.join(PREVIEWS, "promo.png"))

            no_overflow(page, "desktop-1280")
            to1 = text_overflow(page)
            check("overflow.text_desktop", "데스크톱 텍스트 넘침 0", len(to1) == 0, to1)
            check("console.desktop_errors", "데스크톱 콘솔 에러 0", len(tracker.console_errors) == 0, tracker.console_errors[:3])
            check("console.desktop_pageerrors", "데스크톱 페이지 예외 0", len(tracker.page_errors) == 0, tracker.page_errors[:3])
            check("console.desktop_external", "데스크톱 외부 요청 0", len(tracker.external_requests) == 0, tracker.external_requests[:3])
            check("console.desktop_failed", "데스크톱 리소스 실패 0", len(tracker.failed_requests) == 0, tracker.failed_requests[:3])

            # ---- mobile 390 ----
            ctx2 = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
            page2 = ctx2.new_page()
            tracker2 = ConsoleTracker(origin); tracker2.attach(page2, "mobile")
            page2.goto(base + "/", wait_until="load")
            page2.wait_for_timeout(350)
            page2.screenshot(path=os.path.join(PREVIEWS, "mobile_landing.png"), full_page=False)
            no_overflow(page2, "mobile-390")
            page2.click("#mode-sum")
            page2.wait_for_timeout(150)
            no_overflow(page2, "mobile-390-sum")
            page2.click("#mode-items")
            page2.select_option("#key-grundsteuer", "consumption")
            page2.wait_for_timeout(150)
            no_overflow(page2, "mobile-390-share")
            page2.select_option("#key-grundsteuer", "area")
            page2.fill("#area-unit", "400")
            page2.wait_for_timeout(150)
            no_overflow(page2, "mobile-390-invalid")
            page2.fill("#area-unit", "68")
            page2.wait_for_timeout(150)
            page2.eval_on_selector_all("#faq details", "els => els.forEach(e => e.open = true)")
            page2.wait_for_timeout(100)
            no_overflow(page2, "mobile-390-faq-open")
            to2 = text_overflow(page2)
            check("overflow.text_mobile", "모바일 텍스트 넘침 0 (h1·본문 포함)", len(to2) == 0, to2)
            h1fit = page2.evaluate("() => { const h = document.querySelector('#hero-title'); return {sw: h.scrollWidth, cw: h.clientWidth}; }")
            check("overflow.h1_fit", "모바일 h1 'Nebenkostenabrechnung' 컨테이너 안에 맞음", h1fit["sw"] <= h1fit["cw"] + 1, h1fit)

            sizes = page2.evaluate("""() => {
                const pix = s => Array.from(document.querySelectorAll(s)).map(e => { const r = e.getBoundingClientRect(); return {w: Math.round(r.width), h: Math.round(r.height)}; }).filter(x => x.w > 0);
                return {btns: pix('.form-actions .btn'), inputs: pix('input[type=number]'), selects: pix('select')};
            }""")
            check("touch.buttons", "모바일 버튼 터치 높이 ≥ 44px", all(x["h"] >= 44 for x in sizes["btns"]), sizes["btns"])
            check("touch.inputs", "모바일 입력 높이 ≥ 44px", all(x["h"] >= 44 for x in sizes["inputs"]), sizes["inputs"][:5])
            check("touch.selects", "모바일 선택 높이 ≥ 44px", all(x["h"] >= 44 for x in sizes["selects"]), sizes["selects"][:5])

            page2.locator("#ergebnis").screenshot(path=os.path.join(PREVIEWS, "mobile_result.png"))
            page2.screenshot(path=os.path.join(PREVIEWS, "mobile_full.png"), full_page=True)
            check("console.mobile_errors", "모바일 콘솔 에러 0", len(tracker2.console_errors) == 0, tracker2.console_errors[:3])
            check("console.mobile_pageerrors", "모바일 페이지 예외 0", len(tracker2.page_errors) == 0, tracker2.page_errors[:3])
            check("console.mobile_external", "모바일 외부 요청 0", len(tracker2.external_requests) == 0, tracker2.external_requests[:3])

            # ---- OG image ----
            make_og_image(browser, os.path.join(PREVIEWS, "og.png"))
            from PIL import Image
            og = Image.open(os.path.join(PREVIEWS, "og.png"))
            check("og.size", "og.png 1200×630", og.size == (1200, 630), og.size)

            ctx.close(); ctx2.close(); browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            pass

    passed = sum(1 for r in results if r["ok"])
    total = len(results)
    report = {"site": "nebenkosten-rechner", "date": TODAY, "passed": passed, "total": total,
              "failed": [r for r in results if not r["ok"]], "results": results}
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"\n=== {passed}/{total} passed ===")
    if passed != total:
        print("FAILED:", [r["id"] for r in results if not r["ok"]])
        sys.exit(1)


if __name__ == "__main__":
    main()
