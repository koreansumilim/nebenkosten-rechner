/* ==========================================================================
   Nebenblick — Nebenkostenabrechnung-Rechner (BetrKV · HeizKV · § 556 BGB)
   --------------------------------------------------------------------------
   Pure client-side calculator. No server, no login, no network calls.
   Inputs are kept in this browser (localStorage "nebenblick:v1").

   Legal basis (checked 2026-12-23):
     § 2 BetrKV — abschließender Katalog der 17 Betriebskostenarten
     § 556 Abs. 3 BGB — Abrechnung bis 12 Monate nach Ende des
       Abrechnungszeitraums; Einwendungen bis 12 Monate nach Zugang
     § 7 / § 8 HeizkostenV — mindestens 50 %, höchstens 70 % der Heiz- und
       Warmwasserkosten nach erfasstem Verbrauch, Rest nach Wohnfläche
     § 5 Abs. 3 HeizkostenV — nicht fernablesbare Zähler bis 31.12.2026
       nachrüsten oder austauschen; § 6a: monatliche Verbrauchsinformation
     § 7 Abs. 4 CO2KostAufG — fehlt der CO2-Anteil in der Abrechnung,
       kann der Mieter die Heizkosten um 3 % kürzen
   ========================================================================== */
(function () {
  'use strict';

  var STORAGE_KEY = 'nebenblick:v1';

  var POLICY = {
    betrkvNumbers: 17,
    heatingMinShare: 0.5,
    heatingMaxShare: 0.7,
    statementMonths: 12,
    objectionMonths: 12,
    co2ReductionPercent: 3,
    checked: '2026-12-23'
  };

  var ITEM_DEFS = [
    { id: 'grundsteuer', name: 'Grundsteuer', ref: '§ 2 Nr. 1 BetrKV', amount: 1480, key: 'area', share: 0 },
    { id: 'wasser', name: 'Wasser & Entwässerung', ref: '§ 2 Nr. 2–3 BetrKV', amount: 1760, key: 'area', share: 0 },
    { id: 'heizung', name: 'Heizung & Warmwasser', ref: '§ 2 Nr. 4–6 BetrKV · HeizKV', amount: 3600, key: 'consumption', share: 24 },
    { id: 'muell', name: 'Müllbeseitigung', ref: '§ 2 Nr. 8 BetrKV', amount: 980, key: 'persons', share: 0 },
    { id: 'reinigung', name: 'Hausreinigung & Hauswart', ref: '§ 2 Nr. 9 · 14 BetrKV', amount: 2100, key: 'area', share: 0 },
    { id: 'strom', name: 'Beleuchtung (Gemeinschaftsstrom)', ref: '§ 2 Nr. 11 BetrKV', amount: 420, key: 'area', share: 0 },
    { id: 'versicherung', name: 'Sach- & Haftpflichtversicherung', ref: '§ 2 Nr. 13 BetrKV', amount: 520, key: 'area', share: 0 },
    { id: 'garten', name: 'Gartenpflege & Sonstiges', ref: '§ 2 Nr. 10 · 17 BetrKV', amount: 640, key: 'area', share: 0 }
  ];

  var DEFAULTS = {
    year: 2026,
    mode: 'items',
    areaTotal: 320,
    areaUnit: 68,
    personsTotal: 12,
    personsUnit: 3,
    prepaidMonthly: 210,
    prepaidMonths: 12,
    sumTotal: 11500,
    sumKey: 'area',
    sumShare: 24,
    items: ITEM_DEFS.map(function (d) { return { id: d.id, name: d.name, ref: d.ref, amount: d.amount, key: d.key, share: d.share }; })
  };

  var KEY_LABEL = { area: 'Wohnfläche', persons: 'Personen', consumption: 'Verbrauch' };

  /* ------------------------------------------------------------------ utils */
  function $(sel, root) { return (root || document).querySelector(sel); }
  function $all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function numOf(v, fallback) {
    var n = Number(String(v == null ? '' : v).replace(/[^0-9.\-]/g, ''));
    if (!isFinite(n)) return fallback == null ? 0 : fallback;
    return n;
  }
  function nonNeg(v) { return Math.max(0, numOf(v, 0)); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;')
      .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  var eurFmt = new Intl.NumberFormat('de-DE', { style: 'currency', currency: 'EUR', minimumFractionDigits: 2, maximumFractionDigits: 2 });
  function eur(x) { return eurFmt.format(Number(x) || 0); }
  function pct2(ratio) { return (Math.round((Number(ratio) || 0) * 10000) / 100).toFixed(2).replace('.', ',') + ' %'; }
  function pct1(ratio) { return (Math.round((Number(ratio) || 0) * 1000) / 10).toFixed(1).replace('.', ',') + ' %'; }
  function cloneDefaults() { return JSON.parse(JSON.stringify(DEFAULTS)); }

  /* ------------------------------------------------------------ core logic */
  /**
   * compute(state) — pure. All amounts in EUR.
   * state = { year, mode, areaTotal, areaUnit, personsTotal, personsUnit,
   *           prepaidMonthly, prepaidMonths, sumTotal, sumKey, sumShare, items[] }
   */
  function compute(state) {
    state = state || {};
    var mode = state.mode === 'sum' ? 'sum' : 'items';
    var year = Number(state.year) === 2027 ? 2027 : 2026;

    var areaTotal = Math.max(0, Number(state.areaTotal) || 0);
    var areaUnit = Math.max(0, Number(state.areaUnit) || 0);
    var personsTotal = Math.max(0, Number(state.personsTotal) || 0);
    var personsUnit = Math.max(0, Number(state.personsUnit) || 0);
    var prepaidMonthly = Math.max(0, Number(state.prepaidMonthly) || 0);
    var prepaidMonths = Math.max(0, Number(state.prepaidMonths) || 0);

    var areaShare = areaTotal > 0 ? areaUnit / areaTotal : 0;
    var personShare = personsTotal > 0 ? personsUnit / personsTotal : 0;

    var issues = [];
    if (areaTotal <= 0 || areaUnit <= 0) {
      issues.push('Bitte Gesamtwohnfläche und Wohnfläche Ihrer Wohnung größer als 0 angeben.');
    } else if (areaUnit > areaTotal) {
      issues.push('Ihre Wohnfläche (' + eur(areaUnit) + ' m²) ist größer als die Gesamtwohnfläche (' + eur(areaTotal) + ' m²). Bitte die Werte prüfen.');
    }

    var items;
    if (mode === 'sum') {
      items = [{
        id: 'summe', name: 'Betriebskosten gesamt', ref: 'Summe aller Kostenarten',
        amount: Math.max(0, Number(state.sumTotal) || 0),
        key: state.sumKey === 'persons' || state.sumKey === 'consumption' ? state.sumKey : 'area',
        share: Math.max(0, Number(state.sumShare) || 0)
      }];
    } else {
      items = (Array.isArray(state.items) ? state.items : []).map(function (it) {
        return {
          id: it.id, name: it.name || '', ref: it.ref || '',
          amount: Math.max(0, Number(it.amount) || 0),
          key: it.key === 'persons' || it.key === 'consumption' ? it.key : 'area',
          share: Math.max(0, Number(it.share) || 0)
        };
      });
    }

    var needsPersons = items.some(function (it) { return it.key === 'persons' && it.amount > 0; });
    if (needsPersons) {
      if (personsTotal <= 0 || personsUnit <= 0) {
        issues.push('Bitte Anzahl der Personen im Gebäude und in Ihrer Wohnung größer als 0 angeben.');
      } else if (personsUnit > personsTotal) {
        issues.push('Die Zahl der Personen in Ihrer Wohnung (' + personsUnit + ') ist größer als im gesamten Gebäude (' + personsTotal + '). Bitte die Werte prüfen.');
      }
    }

    var rows = items.map(function (it) {
      var share = it.key === 'area' ? areaShare : (it.key === 'persons' ? personShare : it.share / 100);
      if (it.key === 'consumption' && it.share > 100) {
        issues.push('Der Verbrauchsanteil bei „' + it.name + '“ darf höchstens 100 % betragen.');
      }
      var unit = it.amount * share;
      var keyLabel = it.key === 'area' ? 'Fläche' : (it.key === 'persons' ? 'Personen' : 'Verbrauch ' + pct1(it.share / 100).replace(',0 %', ' %'));
      return {
        id: it.id, name: it.name, ref: it.ref, amount: it.amount, key: it.key,
        keyLabel: keyLabel, share: share, unit: unit
      };
    });

    var totalCosts = rows.reduce(function (a, r) { return a + r.amount; }, 0);
    var unitCosts = rows.reduce(function (a, r) { return a + r.unit; }, 0);
    var prepaidTotal = prepaidMonthly * prepaidMonths;
    var diff = prepaidTotal - unitCosts;          // > 0 → Guthaben
    var unitRatio = totalCosts > 0 ? unitCosts / totalCosts : 0;

    var status, label, kicker, stamp, note;
    if (issues.length) {
      status = 'invalid'; label = 'PRÜFEN'; kicker = 'Bitte Eingaben prüfen'; stamp = 'PRÜFEN';
      note = issues[0];
    } else if (diff >= 0) {
      status = 'guthaben'; label = 'GUTHABEN'; kicker = 'Voraussichtliches Guthaben'; stamp = 'GUTHABEN';
      note = 'Ihre Vorauszahlungen (' + eur(prepaidTotal) + ') sind um ' + eur(diff) + ' höher als Ihr Anteil an den Betriebskosten (' + eur(unitCosts) + ').';
    } else {
      status = 'nachzahlung'; label = 'NACHZAHLUNG'; kicker = 'Voraussichtliche Nachzahlung'; stamp = 'NACHZAHLUNG';
      note = 'Ihr Anteil an den Betriebskosten (' + eur(unitCosts) + ') liegt um ' + eur(Math.abs(diff)) + ' über Ihren Vorauszahlungen (' + eur(prepaidTotal) + ').';
    }

    return {
      year: year, mode: mode, status: status, label: label, kicker: kicker, stamp: stamp, note: note,
      issues: issues,
      areaTotal: areaTotal, areaUnit: areaUnit, areaShare: areaShare,
      personsTotal: personsTotal, personsUnit: personsUnit, personShare: personShare,
      prepaidMonthly: prepaidMonthly, prepaidMonths: prepaidMonths, prepaidTotal: prepaidTotal,
      rows: rows, totalCosts: totalCosts, unitCosts: unitCosts, diff: diff,
      balance: Math.abs(diff), unitRatio: unitRatio
    };
  }

  /* ------------------------------------------------------------------ state */
  function readForm() {
    var mode = ($('#mode-sum') && $('#mode-sum').checked) ? 'sum' : 'items';
    var items = ITEM_DEFS.map(function (d) {
      var amtEl = $('#cost-' + d.id), keyEl = $('#key-' + d.id), shareEl = $('#share-' + d.id);
      return {
        id: d.id, name: d.name, ref: d.ref,
        amount: amtEl ? nonNeg(amtEl.value) : d.amount,
        key: keyEl ? keyEl.value : d.key,
        share: shareEl ? nonNeg(shareEl.value) : d.share
      };
    });
    return {
      year: Number(($('#year') || {}).value) === 2027 ? 2027 : 2026,
      mode: mode,
      areaTotal: nonNeg(($('#area-total') || {}).value),
      areaUnit: nonNeg(($('#area-unit') || {}).value),
      personsTotal: nonNeg(($('#persons-total') || {}).value),
      personsUnit: nonNeg(($('#persons-unit') || {}).value),
      prepaidMonthly: nonNeg(($('#prepaid-monthly') || {}).value),
      prepaidMonths: nonNeg(($('#prepaid-months') || {}).value),
      sumTotal: nonNeg(($('#sum-total') || {}).value),
      sumKey: ($('#sum-key') || {}).value || 'area',
      sumShare: nonNeg(($('#sum-share') || {}).value),
      items: items
    };
  }

  function writeForm(st) {
    if (!st) return;
    var setVal = function (sel, v) { var el = $(sel); if (el) el.value = v; };
    setVal('#year', st.year === 2027 ? '2027' : '2026');
    setVal('#area-total', st.areaTotal);
    setVal('#area-unit', st.areaUnit);
    setVal('#persons-total', st.personsTotal);
    setVal('#persons-unit', st.personsUnit);
    setVal('#prepaid-monthly', st.prepaidMonthly);
    setVal('#prepaid-months', st.prepaidMonths);
    setVal('#sum-total', st.sumTotal);
    setVal('#sum-key', st.sumKey || 'area');
    setVal('#sum-share', st.sumShare);
    var modeEl = $(st.mode === 'sum' ? '#mode-sum' : '#mode-items');
    if (modeEl) modeEl.checked = true;
    var map = {};
    (st.items || []).forEach(function (it) { map[it.id] = it; });
    ITEM_DEFS.forEach(function (d) {
      var it = map[d.id] || d;
      setVal('#cost-' + d.id, it.amount);
      setVal('#key-' + d.id, it.key);
      setVal('#share-' + d.id, it.share);
    });
    syncKeyFields();
    syncModeBlocks();
  }

  function saveLocal(st) {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(st)); } catch (e) {}
  }
  function loadLocal() {
    try {
      var raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return null;
      var s = JSON.parse(raw);
      if (!s || typeof s !== 'object') return null;
      return s;
    } catch (e) { return null; }
  }

  function serializeQuery(s) {
    var parts = [
      'y=' + s.year, 'mo=' + s.mode,
      'at=' + s.areaTotal, 'au=' + s.areaUnit,
      'pt=' + s.personsTotal, 'pu=' + s.personsUnit,
      'pz=' + s.prepaidMonthly, 'pn=' + s.prepaidMonths,
      'st=' + s.sumTotal, 'sk=' + s.sumKey, 'ss=' + s.sumShare,
      'c=' + s.items.map(function (i) { return i.amount; }).join(','),
      'k=' + s.items.map(function (i) { return i.key; }).join(','),
      's=' + s.items.map(function (i) { return i.share; }).join(',')
    ];
    return parts.join('&');
  }

  function applyQuery() {
    if (!window.URLSearchParams) return null;
    var p = new URLSearchParams(window.location.search);
    if (!p.has('au') && !p.has('c') && !p.has('st')) return null;
    var st = cloneDefaults();
    st.year = p.get('y') === '2027' ? 2027 : 2026;
    st.mode = p.get('mo') === 'sum' ? 'sum' : 'items';
    if (p.has('at')) st.areaTotal = Math.min(1000000, nonNeg(p.get('at')));
    if (p.has('au')) st.areaUnit = Math.min(1000000, nonNeg(p.get('au')));
    if (p.has('pt')) st.personsTotal = Math.min(100000, nonNeg(p.get('pt')));
    if (p.has('pu')) st.personsUnit = Math.min(100000, nonNeg(p.get('pu')));
    if (p.has('pz')) st.prepaidMonthly = Math.min(1000000, nonNeg(p.get('pz')));
    if (p.has('pn')) st.prepaidMonths = Math.min(36, nonNeg(p.get('pn')));
    if (p.has('st')) st.sumTotal = Math.min(100000000, nonNeg(p.get('st')));
    if (p.has('sk')) st.sumKey = ['area', 'persons', 'consumption'].indexOf(p.get('sk')) >= 0 ? p.get('sk') : 'area';
    if (p.has('ss')) st.sumShare = Math.min(100, nonNeg(p.get('ss')));
    var cs = (p.get('c') || '').split(','), ks = (p.get('k') || '').split(','), ss = (p.get('s') || '').split(',');
    st.items = ITEM_DEFS.map(function (d, i) {
      var key = ks[i]; if (['area', 'persons', 'consumption'].indexOf(key) < 0) key = d.key;
      return {
        id: d.id, name: d.name, ref: d.ref,
        amount: cs[i] != null && cs[i] !== '' ? Math.min(100000000, nonNeg(cs[i])) : d.amount,
        key: key,
        share: ss[i] != null && ss[i] !== '' ? Math.min(100, nonNeg(ss[i])) : d.share
      };
    });
    saveLocal(st);
    return st;
  }

  /* ------------------------------------------------------------------ toast */
  function toast(msg) {
    var el = $('#toast');
    if (!el) return;
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(toast._t);
    toast._t = setTimeout(function () { el.hidden = true; }, 2200);
  }

  function copyText(text, done) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () { toast(done); }, function () { fallbackCopy(text, done); });
    } else { fallbackCopy(text, done); }
  }
  function fallbackCopy(text, done) {
    var ta = document.createElement('textarea');
    ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
    document.body.appendChild(ta); ta.select();
    try { document.execCommand('copy'); toast(done); } catch (e) { toast('Kopieren fehlgeschlagen — bitte Text markieren.'); }
    document.body.removeChild(ta);
  }

  /* ------------------------------------------------------------------ render */
  var lastResult = null;

  function syncKeyFields() {
    ITEM_DEFS.forEach(function (d) {
      var keyEl = $('#key-' + d.id), wrap = $('#share-wrap-' + d.id);
      if (!keyEl || !wrap) return;
      var on = keyEl.value === 'consumption';
      wrap.hidden = !on;
      var inp = $('#share-' + d.id);
      if (inp) inp.disabled = !on;
    });
    var sk = $('#sum-key'), sw = $('#sum-share-wrap');
    if (sk && sw) {
      var on2 = sk.value === 'consumption';
      sw.hidden = !on2;
      var si = $('#sum-share'); if (si) si.disabled = !on2;
    }
  }

  function syncModeBlocks() {
    var sum = $('#mode-sum') && $('#mode-sum').checked;
    var ib = $('#items-block'), sb = $('#sum-block');
    if (ib) ib.hidden = !!sum;
    if (sb) sb.hidden = !sum;
  }

  function render() {
    var st = readForm();
    var r = compute(st);
    lastResult = { state: st, result: r };
    saveLocal(st);

    var setText = function (sel, v) { var el = $(sel); if (el) el.textContent = v; };
    setText('#share-preview', 'Ihr Wohnflächenanteil: ' + pct2(r.areaShare) + ' · Personenanteil: ' + pct2(r.personShare));
    setText('#items-total', eur(r.mode === 'sum' ? r.totalCosts : r.totalCosts));
    setText('#prepaid-total', eur(r.prepaidTotal));
    setText('#jahr-label', String(r.year));

    var stamp = $('#stamp');
    if (stamp) {
      stamp.textContent = r.stamp;
      stamp.setAttribute('data-status', r.status);
    }
    setText('#result-kicker', r.kicker);
    setText('#result-big', r.issues.length ? '—' : eur(r.balance));
    setText('#result-note', r.note);
    setText('#result-costs', r.issues.length ? '—' : eur(r.unitCosts));
    setText('#result-prepaid', r.issues.length ? '—' : eur(r.prepaidTotal));
    setText('#result-prepaid-detail', eur(r.prepaidMonthly) + ' × ' + r.prepaidMonths);
    setText('#result-share', r.issues.length ? '' : 'Ihr Anteil an den Gesamtkosten: ' + pct2(r.unitRatio) + ' (' + eur(r.unitCosts) + ' von ' + eur(r.totalCosts) + ')');

    var inv = $('#invalid-box');
    if (inv) {
      inv.hidden = r.issues.length === 0;
      inv.innerHTML = r.issues.map(function (x) { return '<p>' + esc(x) + '</p>'; }).join('');
    }

    var tbody = $('#result-rows');
    if (tbody) {
      if (r.issues.length) {
        tbody.innerHTML = '';
      } else {
        tbody.innerHTML = r.rows.map(function (row) {
          return '<tr id="row-' + esc(row.id) + '" data-id="' + esc(row.id) + '">' +
            '<th scope="row">' + esc(row.name) + '<small>' + esc(row.ref) + '</small></th>' +
            '<td class="num">' + eur(row.amount) + '</td>' +
            '<td class="key">' + esc(row.keyLabel) + '</td>' +
            '<td class="num unit">' + eur(row.unit) + '</td>' +
            '</tr>';
        }).join('');
      }
    }
    setText('#foot-total', r.issues.length ? '—' : eur(r.totalCosts));
    setText('#foot-unit', r.issues.length ? '—' : eur(r.unitCosts));

    var ergebnis = $('#ergebnis');
    if (ergebnis) ergebnis.setAttribute('data-status', r.status);
  }

  /* ------------------------------------------------------------------ slots */
  function renderSlots() {
    var CFG = window.NEBENBLICK_CONFIG || {};
    var promo = CFG.promoCard || {};
    var promoSlot = document.getElementById('promo-slot');
    if (promoSlot) {
      if (promo.enabled && promo.url) {
        promoSlot.hidden = false; promoSlot.setAttribute('data-slot-state', 'active');
        var bullets = Array.isArray(promo.bullets) && promo.bullets.length
          ? '<ul class="promo-bullets">' + promo.bullets.map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('') + '</ul>' : '';
        promoSlot.innerHTML =
          '<aside class="promo-card" id="promo-card" aria-label="' + esc(promo.title || 'Empfohlenes Produkt') + '">' +
            '<div class="promo-body">' +
              '<span class="promo-badge">' + esc(promo.kicker || 'Empfehlung') + '</span>' +
              '<h3 class="promo-title">' + esc(promo.title || '') + '</h3>' +
              '<p class="promo-desc">' + esc(promo.description || '') + '</p>' + bullets +
              (promo.note ? '<p class="promo-note">' + esc(promo.note) + '</p>' : '') +
            '</div>' +
            '<div class="promo-action"><a class="btn btn-primary" id="promo-cta" href="' + esc(promo.url) + '" target="_blank" rel="' + esc(promo.rel || 'noopener sponsored') + '">' + esc(promo.ctaLabel || 'Ansehen') + '</a></div>' +
          '</aside>';
      } else { promoSlot.hidden = true; promoSlot.setAttribute('data-slot-state', 'off'); promoSlot.innerHTML = ''; }
    }
  }

  /* ------------------------------------------------------------------ summary */
  function summaryText() {
    if (!lastResult) return '';
    var r = lastResult.result;
    var lines = [];
    lines.push('Nebenblick — Nebenkostenabrechnung ' + r.year);
    if (r.issues.length) {
      lines.push('Bitte Eingaben prüfen: ' + r.issues.join(' '));
    } else {
      lines.push('Summe Ihrer Betriebskosten: ' + eur(r.unitCosts) + ' (von ' + eur(r.totalCosts) + ' gesamt, Anteil ' + pct2(r.unitRatio) + ')');
      lines.push('Geleistete Vorauszahlungen (' + eur(r.prepaidMonthly) + ' × ' + r.prepaidMonths + '): ' + eur(r.prepaidTotal));
      lines.push('Ergebnis: ' + r.kicker + ' — ' + eur(r.balance));
      lines.push('Aufstellung: ' + r.rows.map(function (row) { return row.name + ' ' + eur(row.unit); }).join(' · '));
    }
    lines.push('Unverbindliche Orientierung, keine Rechts- oder Steuerberatung. ' + ((window.NEBENBLICK_CONFIG && window.NEBENBLICK_CONFIG.siteUrl) || ''));
    return lines.join('\n');
  }

  /* ------------------------------------------------------------------- init */
  function init() {
    renderSlots();

    var form = $('#nb-form');
    if (form) {
      form.addEventListener('input', function () { syncKeyFields(); render(); });
      form.addEventListener('change', function () { syncKeyFields(); syncModeBlocks(); render(); });
      form.addEventListener('submit', function (e) {
        e.preventDefault();
        syncKeyFields(); syncModeBlocks(); render();
        var rc = $('#ergebnis');
        if (rc && rc.scrollIntoView) rc.scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
    }

    var resetBtn = $('#reset-btn');
    if (resetBtn) {
      resetBtn.addEventListener('click', function () {
        writeForm(cloneDefaults());
        render();
        toast('Auf Standardwerte zurückgesetzt.');
      });
    }

    var copyLink = $('#copy-link');
    if (copyLink) {
      copyLink.addEventListener('click', function () {
        var st = readForm();
        var url = (window.NEBENBLICK_CONFIG && window.NEBENBLICK_CONFIG.siteUrl ? window.NEBENBLICK_CONFIG.siteUrl : window.location.origin + window.location.pathname) + '?' + serializeQuery(st);
        copyText(url, 'Link kopiert.');
      });
    }
    var copyResult = $('#copy-result');
    if (copyResult) {
      copyResult.addEventListener('click', function () { copyText(summaryText(), 'Ergebnis kopiert.'); });
    }

    var applied = applyQuery();
    if (applied) {
      writeForm(applied);
    } else {
      var saved = loadLocal();
      if (saved) writeForm(saved); else writeForm(cloneDefaults());
    }
    syncKeyFields(); syncModeBlocks();
    render();
  }

  /* expose for tests and the console */
  window.NEBENBLICK = { compute: compute, DEFAULTS: DEFAULTS, ITEM_DEFS: ITEM_DEFS, POLICY: POLICY };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
