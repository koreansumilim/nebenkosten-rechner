/* ==========================================================================
   Nebenblick — Nebenkostenabrechnung-Rechner (BetrKV · HeizKV · § 556 BGB)
   --------------------------------------------------------------------------
   Edit this file to change the site URL or the product card.
   No build step: GitHub Pages serves these files as-is.

   1) siteUrl   — canonical · og:url · og:image · share links
   2) promoCard — 2-team Gumroad Vermieter-Paket card (main and only CTA)
   3) Cost categories and allocation rules live in app.js (§ 2 BetrKV,
      HeizkostenV § 7/§ 8, § 556 Abs. 3 BGB — checked 2026-12-23)
   ========================================================================== */
window.NEBENBLICK_CONFIG = {
  siteName: 'Nebenblick — Nebenkostenabrechnung-Rechner',
  publisherName: 'KJI Studio',
  siteUrl: 'https://koreansumilim.github.io/nebenkosten-rechner/',
  updated: '2026-12-23',

  /* Main CTA — 2-team Gumroad Vermieter-Paket (€19) */
  promoCard: {
    enabled: true,
    kicker: 'Vermieter-Paket Deutschland 2027 (1–5 Einheiten)',
    title: '1–5 Einheiten komplett verwalten: Mieteingänge, Anlage V, Fristenkalender & Übergabeprotokoll',
    description: 'Das Vermieter-Paket für 1–5 Einheiten läuft ohne Notion-Abo und ohne Cloud: Mieteingänge (Soll/Ist), Nebenkostenabrechnung, Werbungskosten und Anlage V, Instandhaltung, Fristenkalender mit D-Day und Übergabeprotokoll — als Excel-Datei (.xlsx), für LibreOffice (.ods) und als druckbares PDF.',
    bullets: ['Mieteingänge (Soll/Ist)', 'Nebenkostenabrechnung', 'Anlage V & Werbungskosten', 'Fristenkalender & Übergabeprotokoll'],
    ctaLabel: 'Vermieter-Paket für 19 € ansehen',
    url: 'https://standby76.gumroad.com/l/vermieter-paket-deutschland-2027',
    note: 'Einmalzahlung · sofortiger Download · KJI Studio',
    rel: 'noopener sponsored'
  }
};
