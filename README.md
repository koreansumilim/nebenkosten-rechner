# Nebenblick — Nebenkostenabrechnung-Rechner (BetrKV · HeizKV · § 556 BGB)

`https://koreansumilim.github.io/nebenkosten-rechner/` · GitHub 저장소 `koreansumilim/nebenkosten-rechner` (Public · GitHub Pages `main` / `(root)`)

독일어(Deutsch, EUR, **Sie 체**) 무료 웹툴 · 브랜드 **Nebenblick** · 배포 **KJI Studio** · 순수 클라이언트 계산기(localStorage, 서버 저장 없음) · 쿠팡 배너 없음 · 해외 제휴 링크 없음(대표님 최종 지시 `[#14502]`).

## 구성

- `index.html` — 히어로·관리비 계산기(비용 항목·배분 방식·선납금·연도)·가이드·규정표·FAQ(10문항, JSON-LD FAQPage 일치)·출처·면책
- `styles.css` — 크림/테라코타/페트롤, 산세리프, "Quittung"(영수증) 레이아웃 + NACHZAHLUNG/GUTHABEN 스탬프
- `app.js` — `compute()` 순수 계산 로직, 렌더링, URL 쿼리 공유, localStorage
- `config.js` — 사이트 URL, 2팀 Gumroad Vermieter-Paket Deutschland 2027 CTA(€19)만
- `tests/verify.py` → `tests/report.json` — Playwright 로컬 전수 검증
- `previews/` — og.png(1200×630), landing/result/promo/mobile 캡처

## 기능

- **Grunddaten**: Gesamtwohnfläche·Wohnfläche m², Personen im Gebäude·in der Wohnung → Wohnflächen- & Personenanteil
- **Kostenarten** (8종 기본값, § 2 BetrKV): Grundsteuer, Wasser & Entwässerung, Heizung & Warmwasser, Müllbeseitigung, Hausreinigung & Hauswart, Beleuchtung, Sach- & Haftpflichtversicherung, Gartenpflege & Sonstiges — 각 항목 **Schlüssel** 선택: Wohnfläche / Personen / Verbrauch(%)
- **Summenmodus**: "Nur Gesamtbetrag (Summe)" — 총액 + 일괄 배분 방식
- **Vorauszahlung**: 월 선납금 × 개월 수 차감 → **Nachzahlung** 또는 **Guthaben** (스탬프 표시)
- 결과 **내역표**(Kostenart · Gesamt · Schlüssel · Ihr Anteil), 총계·비율, 복사, URL 공유, localStorage
- 오류 처리: 면적 0/초과, 인원 초과, Verbrauchsanteil > 100 % → PRÜFEN 상태와 안내문
- 기준: § 2 BetrKV(17종), § 556 Abs. 3 BGB(12개월 통지·이의), HeizKV § 7/§ 8(50–70 % 소비), § 12(15 % 감액), § 5 Abs. 3(2026-12-31 원격검침 의무), CO2KostAufG § 7(3 % 감액)

## 수익화

- 메인·유일 CTA: **Vermieter-Paket Deutschland 2027 (1–5 Einheiten)** (€19) — https://standby76.gumroad.com/l/vermieter-paket-deutschland-2027 (`rel="noopener sponsored"`)
- EverBee/ListingPull 등 해외 제휴 링크 없음

## 기준

- BetrKV § 2, HeizKV § 5/§ 7/§ 8/§ 12, § 556 BGB, CO2KostAufG § 7 확인: **2026-12-23**
- 면책: Orientierung, keine Rechts- oder Steuerberatung — 법률·세무 자문 아님, 최신 규정은 공식 기관·전문가 확인
