/* Plug Map site. Plain JavaScript, no dependencies, no build step.
 *
 * Data (written by `python -m plugmap site`):
 *   data/index.json        categories, vocabulary, layers, proposals, method counts
 *   data/<slug>.json       one per mapped category: { category, tools: [...] }
 *   data/links.json        every link between tools, tiered (plugmap/links.py; format in docs/claims.md)
 *   data/converters.json   tools that read one format and write another (plugmap/converters.py; same doc)
 *
 * Tool keys:  n name, u repo URL, c category, sc sub-category, st stars, a last commit date,
 *             d description, k commit hash read, p Package-URL, pb how the PURL was derived,
 *             cl claims: [{ i term id, r role, m method, e evidence, f file, l line, n count,
 *                           x where a code call was found when not in main code: tests | examples }]
 *
 * Routes:  #/  ·  #/category/<slug>  ·  #/tool/<host/owner/repo>  ·  #/term/<term id>  ·  #/converters  ·  #/vocabulary  ·  #/about
 *
 * All text from the data (descriptions, README quotes, code lines) is inserted as text nodes,
 * never as HTML, because it comes from third-party repositories.
 */
(function () {
  'use strict';

  var main = document.getElementById('main');
  var D = null;          // prepared data
  var catState = {};     // per-category UI state: { sub, q, limit }
  var convQ = '';        // filter on the converters page
  var lookupQ = '';      // the home page lookup, kept while browsing
  var lookupItems = null;
  var PAGE = 30;

  // ---------- tiny DOM helper ----------
  function h(tag, attrs) {
    var el = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        var v = attrs[k];
        if (v == null || v === false) { return; }
        if (k === 'class') { el.className = v; }
        else if (k === 'style') { el.setAttribute('style', v); }
        else if (k.slice(0, 2) === 'on') { el.addEventListener(k.slice(2), v); }
        else { el.setAttribute(k, v === true ? '' : v); }
      });
    }
    for (var i = 2; i < arguments.length; i++) { add(el, arguments[i]); }
    return el;
  }
  function add(el, c) {
    if (c == null || c === false) { return; }
    if (Array.isArray(c)) { c.forEach(function (x) { add(el, x); }); return; }
    el.appendChild(c.nodeType ? c : document.createTextNode(String(c)));
  }
  function fmt(n) { return Number(n || 0).toLocaleString('en'); }
  function bar(frac, color, cls) {
    var w = Math.max(0, Math.min(100, Math.round(frac * 1000) / 10));
    return h('span', { class: cls || 'track' }, h('span', { class: 'fill ' + color, style: 'width:' + w + '%' }));
  }
  function plural(n, one, many) { return fmt(n) + ' ' + (n === 1 ? one : (many || one + 's')); }

  // ---------- term marks ----------
  // A term's official logo where it has one (files in logos/, sources in logos/SOURCES.md), otherwise
  // a drawn tile: a short name tinted by kind, with a folded corner for file formats.
  // The mark always sits next to the term's name, so it is decorative and hidden from screen readers.
  // Term id -> extension of its logo file, logos/<id>.<ext>.
  var LOGOS = {
    bacnet: 'svg', brick: 'png', canbus: 'svg', cim: 'svg', citygml: 'png', dlms: 'png', dnp3: 'png',
    earth_obs: 'svg', eia: 'svg', energyplus: 'png', entsoe: 'svg', era5: 'svg', fmi: 'svg',
    frictionless: 'svg', gridlabd: 'png', grpc: 'svg', gym: 'svg', haystack: 'svg', hdf5: 'svg',
    home_assistant: 'svg', hoymiles: 'png', iamc: 'png', iec104: 'svg', iec61850: 'svg', ieee2030_5: 'svg',
    inverter_deye: 'png', inverter_foxess: 'png', inverter_goodwe: 'svg', inverter_huawei: 'svg',
    inverter_lux: 'png', inverter_solis: 'svg', inverter_sunsynk: 'png', json: 'svg', knx: 'svg',
    linked_data: 'svg', lorawan: 'svg', matpower: 'png', mcp: 'svg', messageix: 'svg', modbus: 'svg',
    modelica: 'svg', mqtt: 'svg', nasapower: 'svg', netcdf: 'png', ninja: 'png', ocpi: 'png', ocpp: 'png',
    oemof: 'svg', oeo: 'svg', openadr: 'png', opendss: 'png', openmdao: 'png', openmeteo: 'png',
    openpaygo: 'svg', openvsp: 'png', osemosys: 'png', osm: 'svg', pandapower: 'svg', parquet: 'svg',
    plexos: 'png', powermodels: 'svg', psse: 'svg', pvlib: 'png', pybamm: 'svg', pypsa: 'svg',
    sensorthings: 'svg', sienna: 'png', solax: 'png', sts: 'png', sunspec: 'png', timeseries_db: 'svg',
    yaml: 'svg', zarr: 'svg', zigbee: 'svg'
  };
  var ON_DARK = {};  // logos with white ink, shown on a dark tile
  // Wordmarks and other logos wider than about 2:1, shown on a wide tile.
  var WIDE = {
    bacnet: 1, citygml: 1, dnp3: 1, era5: 1, gridlabd: 1, grpc: 1, haystack: 1, hdf5: 1, hoymiles: 1,
    ieee2030_5: 1, inverter_deye: 1, inverter_goodwe: 1, inverter_lux: 1, knx: 1, lorawan: 1, modbus: 1,
    nasapower: 1, openadr: 1, opendss: 1, openmdao: 1, openpaygo: 1, pandapower: 1, plexos: 1, psse: 1,
    solax: 1
  };
  var SHORT = { csv: 'CSV', excel: 'XLS', geojson: 'GEO', raster_gis: 'TIF', vector_gis: 'SHP', rest_api: 'API', sql: 'SQL',
    weather_files: 'EPW', rts_gmlc: 'RTS', openfast_files: 'FST', rs485: '485', i2c: 'I²C', avrswap: 'SWAP', gbxml: 'gbXML',
    psu_wopwop: 'WOP', openfast: 'FAST', openfoam: 'FOAM', hawc2: 'HAWC2', thermosteam: 'TMS', pvgis: 'PVGIS', opcua: 'OPC' };
  var DOC_KINDS = { format: true, generic: true };
  // Like an element symbol: "MQTT" -> "MQTT", "US EIA" -> "UE", "oemof" -> "Oe", "Renewables.ninja" -> "Re"
  function monogram(label) {
    var words = label.replace(/\(.*?\)/g, '').split(/[\s\/·-]+/).filter(Boolean);
    if (/^[A-Z0-9]{2,4}$/.test(words[0] || '')) { return words[0]; }
    if (words.length > 1) { return (words[0][0] + words[1][0]).toUpperCase(); }
    var w = words[0] || '?';
    return w[0].toUpperCase() + (w[1] || '').toLowerCase();
  }
  function fallbackMark(k, cls) {
    var term = D.V[k] || { l: k, k: 'generic' }, text = SHORT[k] || monogram(term.l);
    return h('span', { class: cls + ' mark--fb mark--' + term.k + (DOC_KINDS[term.k] ? ' mark--doc' : ''), 'aria-hidden': 'true',
      'data-len': String(Math.min(text.length, 5)) }, text);
  }
  function mark(k, size) {
    var cls = 'mark' + (size ? ' mark--' + size : '');
    if (!LOGOS[k]) { return fallbackMark(k, cls); }
    var tile = h('span', { class: cls + (WIDE[k] ? ' mark--wide' : '') + (ON_DARK[k] ? ' mark--on-dark' : ''), 'aria-hidden': 'true' });
    add(tile, h('img', { src: 'logos/' + k + '.' + LOGOS[k], alt: '', loading: 'lazy', decoding: 'async',
      onerror: function () { tile.replaceWith(fallbackMark(k, cls)); } }));
    return tile;
  }
  // In rows, a mark sits in a slot as wide as a wide tile, so the names after it line up.
  function slot(k, size) { return h('span', { class: 'mark-slot' + (size ? ' mark-slot--' + size : '') }, mark(k, size)); }
  // A term's name with its mark in front, for rows and lists. The name links to the term's page.
  function termName(k, size, nameAttrs) {
    return h('span', { class: 'term-name' }, slot(k, size), termLink(k, nameAttrs));
  }
  function termLink(k, attrs) {
    var a = Object.assign({}, attrs || {}, { href: termHref(k) });
    a['class'] = 'term-link' + (a['class'] ? ' ' + a['class'] : '');
    return h('a', a, D.V[k].l);
  }
  var KIND_NAME = { format: 'format', protocol: 'protocol', standard: 'standard', source: 'data source', ecosystem: 'ecosystem', generic: 'general' };

  // ---------- routing ----------
  function toolKey(t) { return t.u.replace(/^https?:\/\//, '').replace(/\/$/, ''); }
  function toolHref(t) { return '#/tool/' + encodeURIComponent(toolKey(t)); }
  function catHref(slug) { return '#/category/' + slug; }
  function termHref(k) { return '#/term/' + encodeURIComponent(k); }
  function decode(s) { try { return decodeURIComponent(s); } catch (e) { return s; } }

  function route() {
    var hash = location.hash.replace(/^#\/?/, '');
    var parts = hash.split('/');
    var view = parts[0] || '';
    setNav(view);
    if (!D) { return; }
    main.textContent = '';
    if (view === 'category' && D.catBySlug[parts[1]] && D.catBySlug[parts[1]].s === 'mapped') {
      renderCategory(D.catBySlug[parts[1]]);
    } else if (view === 'tool' && D.byKey[decodeURIComponent(parts.slice(1).join('/'))]) {
      renderTool(D.byKey[decodeURIComponent(parts.slice(1).join('/'))]);
    } else if (view === 'term') {
      renderTerm(decode(parts.slice(1).join('/')));
    } else if (view === 'vocabulary') {
      renderVocab();
    } else if (view === 'converters') {
      renderConverters();
    } else if (view === 'about') {
      renderAbout();
    } else {
      renderOverview();
    }
    window.scrollTo(0, 0);
  }
  function setNav(view) {
    var current = view === 'vocabulary' || view === 'about' || view === 'converters' ? view : view === 'term' ? 'vocabulary' : 'catalog';
    Array.prototype.forEach.call(document.querySelectorAll('[data-nav]'), function (a) {
      if (a.getAttribute('data-nav') === current) { a.setAttribute('aria-current', 'page'); } else { a.removeAttribute('aria-current'); }
    });
  }
  function crumbs(items) {
    var nav = h('nav', { class: 'crumbs', 'aria-label': 'Breadcrumb' }, h('a', { href: '#/' }, 'Catalog'));
    items.forEach(function (it, i) {
      add(nav, h('span', { 'aria-hidden': 'true' }, '›'));
      add(nav, i === items.length - 1 ? h('span', { class: 'here' }, it.label) : h('a', { href: it.href }, it.label));
    });
    return nav;
  }

  // ---------- data preparation ----------
  function prep(index, catFiles, linkFile, convFile) {
    var V = index.vocab;
    var spec = function (k) { return V[k] && V[k].k !== 'generic'; };
    var tools = [];
    catFiles.forEach(function (f) { f.tools.forEach(function (t) { tools.push(t); }); });
    tools.forEach(function (t, i) {
      t.idx = i; t.plugs = new Set(); t.reads = new Set(); t.writes = new Set(); t.any = new Set();
      t.up = []; t.down = [];  // links from data/links.json where this tool reads / writes
      t.cl.forEach(function (c) {
        if (!V[c.i]) { return; }
        t.any.add(c.i);
        if (spec(c.i)) {
          t.plugs.add(c.i);
          // Direction comes from the tool's own code. A test that writes a fixture file doesn't
          // mean the tool exports that format, so calls found only in tests or examples don't count.
          if (c.m === 'code' && !c.x && c.r === 'reads') { t.reads.add(c.i); }
          if (c.m === 'code' && !c.x && c.r === 'writes') { t.writes.add(c.i); }
        }
      });
    });
    // Every claim about each term, with its tool and its position in the tool's `cl`.
    var byTerm = {};
    tools.forEach(function (t) {
      t.cl.forEach(function (c, ci) { if (V[c.i]) { (byTerm[c.i] = byTerm[c.i] || []).push({ t: t, c: c, ci: ci }); } });
    });
    var N = tools.length, df = {}, anyCount = {};
    tools.forEach(function (t) {
      t.plugs.forEach(function (k) { df[k] = (df[k] || 0) + 1; });
      t.any.forEach(function (k) { anyCount[k] = (anyCount[k] || 0) + 1; });
    });
    // Rarer shared formats say more about a real connection than CSV does: weight by inverse frequency.
    var idf = {};
    Object.keys(df).forEach(function (k) { idf[k] = Math.log(N / df[k]); });
    var byCat = {}, catBySlug = {}, byKey = {};
    index.cats.forEach(function (c) { byCat[c.n] = []; catBySlug[c.slug] = c; });
    tools.forEach(function (t) { (byCat[t.c] = byCat[t.c] || []).push(t); byKey[toolKey(t)] = t; });
    // Links are worked out once, in Python (plugmap/links.py), and arrive grouped by tier.
    // Each term entry points at the claim on each side: { k term, wc writer's claim, rc reader's claim, shared names }.
    var tiers = index.tiers || [], links = [];
    var ends = linkFile.tools.map(function (k) { return byKey[k]; });
    tiers.forEach(function (id, rank) {
      (linkFile.links[id] || []).forEach(function (row) {
        var w = ends[row[0]], r = ends[row[1]];
        if (!w || !r) { return; }
        var l = { w: w, r: r, tier: id, rank: rank, terms: (row[2] || []).map(function (v) { return { k: v[0], wc: v[1], rc: v[2], shared: v[3] || [] }; }) };
        // A direct link: r declares w's package. Entries in r's manifests: file, name as written,
        // scope (runtime or optional), extra, and "conda→pypi" when a conda name matched a PyPI one.
        l.deps = (row[3] || []).map(function (d) { return { f: d[0], n: d[1], s: d[2], x: d[3] || null, cr: d[4] || null }; })
          .sort(function (a, b) { return (a.s === 'runtime' ? 0 : 1) - (b.s === 'runtime' ? 0 : 1) || (a.cr ? 1 : 0) - (b.cr ? 1 : 0); });
        if (l.deps.length) {
          l.scope = l.deps.some(function (d) { return d.s === 'runtime'; }) ? 'runtime' : 'optional';
          l.cross = l.deps.every(function (d) { return d.cr; });
        }
        // Whether r's own code imports w's package: main, examples_or_tests, no or unknown, with the
        // first import line (file, line) when there is one. Absent in data from before it was recorded.
        l.imp = row[4] ? { s: row[4][0], f: row[4][1] || null, l: row[4][2] || null } : null;
        links.push(l); w.down.push(l); r.up.push(l);
      });
    });
    // Converters, also from Python (plugmap/converters.py): { a from term, b to term, items: [{ t tool, rc read claim, wc write claim }] }.
    var conv = [], convFrom = {}, convTo = {};
    var convTools = convFile.tools.map(function (k) { return byKey[k]; });
    convFile.pairs.forEach(function (row) {
      if (!V[row[0]] || !V[row[1]]) { return; }
      var p = { a: row[0], b: row[1], items: row[2].map(function (v) { return { t: convTools[v[0]], rc: v[1], wc: v[2] }; })
        .filter(function (it) { return it.t && it.t.cl[it.rc] && it.t.cl[it.wc]; }) };
      if (!p.items.length) { return; }
      conv.push(p);
      (convFrom[p.a] = convFrom[p.a] || []).push(p);
      (convTo[p.b] = convTo[p.b] || []).push(p);
    });
    var layerTitle = {};
    (index.layers || []).forEach(function (l) { layerTitle[l.id] = l.id === 'core' ? 'core' : l.title.toLowerCase(); });
    return { raw: index, V: V, spec: spec, sem: function (k) { return !!(V[k] && V[k].sem); }, tools: tools, N: N, df: df, anyCount: anyCount, idf: idf,
      byTerm: byTerm, tiers: tiers, links: links, conv: conv, convFrom: convFrom, convTo: convTo, byCat: byCat, catBySlug: catBySlug, byKey: byKey,
      layerTitle: layerTitle,
      mapped: index.cats.filter(function (c) { return c.s === 'mapped'; }) };
  }
  // "2026-10-11" -> "11 Oct 2026", without Date(), which can shift the day across time zones.
  var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  function fmtDay(iso) {
    var p = (iso || '').split('-');
    return p.length === 3 ? +p[2] + ' ' + MONTHS[+p[1] - 1] + ' ' + p[0] : '';
  }
  // When the mapped categories were read: one day, or a range once categories are mapped on different days.
  function snapshotText(snap) {
    if (!snap) { return ''; }
    return snap.first === snap.last ? fmtDay(snap.last) : fmtDay(snap.first) + ' – ' + fmtDay(snap.last);
  }
  // When the claims were made from those repositories: shown when a re-extraction made it differ.
  function extractedText(idx) {
    var t = snapshotText(idx.extracted);
    return t && t !== snapshotText(idx.snapshot) ? t : '';
  }
  // Labels for the link tiers in data/links.json, by id. The order, strongest first, is `tiers` in index.json,
  // set by the accuracy sample (docs/accuracy.md): direct, domain, names, container.
  // Colours: ink for a declared dependency, blue for a domain format, grey for weak evidence (shared
  // variable names, which didn't show that files match when checked, and a container format only).
  // A tier listed here but not yet in `tiers` is simply never shown.
  var TIER = {
    direct: { name: 'Direct dependency', tone: 'ink',
      note: 'One tool lists the other’s package as a dependency it needs to run or for an optional feature, not only for tests or docs.' },
    domain: { name: 'Domain format', tone: 'blue',
      note: 'The format fixes what the data means, not only how it is stored.' },
    names: { name: 'Same variable names in code', tone: 'grey',
      note: 'Both tools’ code names the same variables in the files that read and write this format. In a checked sample, this rarely meant the files match.' },
    container: { name: 'Container format only', tone: 'grey',
      note: 'They share a file format, but nothing found shows the contents line up.' }
  };
  function tierInfo(id) { return TIER[id] || { name: id, tone: 'grey', note: '' }; }
  // The terms of a link that earned its tier: the domain formats, or the ones with shared names.
  // For a container link, every term. A direct link earned its tier from a manifest, not a format.
  function earned(id, v) {
    if (id === 'direct') { return false; }
    if (id === 'names') { return v.shared.length > 0; }
    if (id === 'domain') { return D.sem(v.k); }
    return true;
  }
  // How a direct link's dependency is declared: "optional extra ‘tsam’", "optional", "" for runtime;
  // and whether it rests only on a conda package matched to the PyPI name.
  function depScope(l) {
    if (l.scope !== 'optional') { return ''; }
    var x = l.deps.filter(function (d) { return d.x; })[0];
    return x ? 'optional extra ‘' + x.x + '’' : 'optional';
  }
  // The evidence of a direct link: the dependent's manifest entry, linked at the commit that was read.
  // `brief` leaves out the scope, for rows that already say it.
  function depEvidence(l, cls, brief) {
    var d = l.deps[0], href = evidenceLink(l.r, { f: d.f });
    return h('span', { class: cls || 'ev' }, l.r.n + ' declares ', h('span', { class: 'mono' }, d.n), ' in ',
      href ? h('a', { href: href, target: '_blank', rel: 'noopener' }, d.f) : d.f,
      [brief ? '' : depScope(l), l.cross ? 'a conda package matched to the PyPI name' : ''].filter(Boolean).map(function (s) { return ' · ' + s; }).join(''),
      l.deps.length > 1 ? ' (+' + (l.deps.length - 1) + ' more)' : '',
      depImport(l));
  }
  // Whether the dependent's own code imports the package: the first import line, linked at the commit
  // that was read, or that it is declared but not imported. A declaration alone isn't use, so the
  // difference is shown rather than hidden; the link keeps its tier either way.
  function depImport(l) {
    var m = l.imp;
    if (!m) { return null; }
    var place = function () {
      var at = m.f + (m.l ? ':' + m.l : ''), href = evidenceLink(l.r, { f: m.f, l: m.l });
      return h('span', { class: 'mono' }, href ? h('a', { href: href, target: '_blank', rel: 'noopener' }, at) : at);
    };
    if (m.s === 'main' && m.f) { return h('span', null, ' · imported in ', place()); }
    if (m.s === 'examples_or_tests' && m.f) {
      return h('span', { class: 'muted' }, ' · declared, not imported in main code (only in examples or tests: ', place(), ')');
    }
    if (m.s === 'no') { return h('span', { class: 'muted' }, ' · declared, not imported in main code'); }
    return h('span', { class: 'muted' }, ' · imports not checked');
  }
  // Every directed link in the mapped data (one tool declares another's package as a dependency, or
  // writes a format in its own code that another reads in its own code), counted once per pair, by tier.
  // `on` counts, for direct links, how many tools depend on each tool.
  function linkStrength() {
    var out = { total: D.links.length, n: {}, terms: {}, profiles: {}, on: {} };
    D.tiers.forEach(function (id) { out.n[id] = 0; out.terms[id] = {}; });
    D.links.forEach(function (l) {
      var profiles = {};
      out.n[l.tier]++;
      if (l.tier === 'direct') { out.on[l.w.idx] = (out.on[l.w.idx] || 0) + 1; }
      l.terms.forEach(function (v) {
        v.shared.forEach(function (x) { profiles[x.split(':')[0]] = true; });
        // Name the format that earned the label, not a container the same two tools also share.
        if (earned(l.tier, v)) { out.terms[l.tier][v.k] = (out.terms[l.tier][v.k] || 0) + 1; }
      });
      Object.keys(profiles).forEach(function (id) { out.profiles[id] = (out.profiles[id] || 0) + 1; });
    });
    return out;
  }
  function layerName(k) { return D.layerTitle[D.V[k].layer] || D.V[k].layer; }

  // ---------- overview ----------
  function renderOverview() {
    var idx = D.raw, m = idx.methods || {};
    var claims = (m.code || 0) + (m.dependency || 0) + (m.readme || 0);
    var common = Object.keys(D.df).sort(function (a, b) { return D.df[b] - D.df[a]; }).slice(0, 10);
    add(main, h('section', { class: 'hero' },
      h('h1', null, 'Which open-source sustainability tools share data formats?'),
      h('p', { class: 'lede' }, 'Plug Map reads each tool’s code and shows the formats it reads and writes, with evidence. Shared formats, not verified compatibility.'),
      lookup(),
      common.length ? h('nav', { class: 'hero-marks', 'aria-label': 'Found most often' },
        common.map(function (k) { return h('a', { class: 'hero-mark', href: termHref(k), title: D.V[k].l, 'aria-label': D.V[k].l }, mark(k)); })) : null,
      h('p', { class: 'hero-meta' }, plural(D.tools.length, 'tool') + ' · ' + plural(claims, 'claim'),
        idx.snapshot ? [' · ', h('a', { href: '#/about' }, 'snapshot ' + snapshotText(idx.snapshot))] : null)));

    // Mapped categories are the way in; the rest are named once, in rollout order.
    var waiting = idx.cats.filter(function (c) { return c.s !== 'mapped'; });
    var next = waiting.filter(function (c) { return c.s === 'next'; });
    add(main, h('section', { class: 'stack' },
      h('h2', null, 'Categories'),
      h('div', { class: 'cat-list' }, D.mapped.map(function (c) {
        return h('a', { class: 'cat-row', href: catHref(c.slug) },
          h('span', { class: 'cat-name' }, c.n),
          h('span', { class: 'cat-count' }, plural((D.byCat[c.n] || []).length, 'tool')));
      })),
      waiting.length ? h('p', { class: 'small muted' }, next.length
        ? 'Next: ' + next.map(function (c) { return c.n; }).join(', ') + (waiting.length > next.length ? ' · ' + (waiting.length - next.length) + ' more queued' : '')
        : waiting.length + ' more categories queued') : null));
  }

  // ---------- lookup ----------
  // One box over terms (label and id) and tools (name and repository), leading to the term or tool page.
  // Results are plain links; Enter in the box opens the first one, the arrow keys move through them.
  function words(s) { return ' ' + s.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim() + ' '; }
  function lookupIndex() {
    if (lookupItems) { return lookupItems; }
    lookupItems = Object.keys(D.V).map(function (k) {
      return { term: k, hay: [words(D.V[k].l), words(k)], n: D.anyCount[k] || 0, href: termHref(k) };
    }).concat(D.tools.map(function (t) {
      return { tool: t, hay: [words(t.n), words(toolKey(t))], n: t.st || 0, href: toolHref(t) };
    }));
    return lookupItems;
  }
  // 4 whole name, 3 start of the name, 2 start of a word, 1 anywhere; every word of the query must match.
  function lookupScore(item, q) {
    var qs = q.trim().split(' '), best = 0;
    item.hay.forEach(function (hay) {
      if (!qs.every(function (w) { return hay.indexOf(w) >= 0; })) { return; }
      var sc = hay === ' ' + q.trim() + ' ' ? 4 : hay.indexOf(' ' + q.trim()) === 0 ? 3 : hay.indexOf(' ' + qs[0]) >= 0 ? 2 : 1;
      best = Math.max(best, sc);
    });
    return best;
  }
  function lookupFind(raw) {
    var q = words(raw).trim();
    if (!q) { return []; }
    return lookupIndex().map(function (it) { return { it: it, s: lookupScore(it, q) }; })
      .filter(function (r) { return r.s > 0; })
      .sort(function (a, b) { return (b.s - a.s) || ((a.it.term ? 0 : 1) - (b.it.term ? 0 : 1)) || (b.it.n - a.it.n); })
      .map(function (r) { return r.it; });
  }
  function lookup() {
    var MAX = 8;
    var input = h('input', { id: 'lookup', class: 'search lookup-input', type: 'search', autocomplete: 'off', spellcheck: 'false',
      value: lookupQ, placeholder: 'e.g. NetCDF, MATPOWER, ERA5, PyPSA', 'aria-describedby': 'lookup-hint',
      oninput: function (e) { lookupQ = e.target.value; draw(); },
      onkeydown: function (e) {
        if (e.key === 'ArrowDown') { var a = list.querySelector('a'); if (a) { e.preventDefault(); a.focus(); } }
      } });
    var status = h('p', { class: 'sr-only', role: 'status' });
    var list = h('ul', { class: 'lookup-results', 'aria-label': 'Matches' });
    var more = h('p', { class: 'small muted' });
    // Arrow keys between results; up from the first goes back to the box, Escape too.
    list.addEventListener('keydown', function (e) {
      var links = Array.prototype.slice.call(list.querySelectorAll('a')), i = links.indexOf(document.activeElement);
      if (i < 0) { return; }
      if (e.key === 'ArrowDown' && i < links.length - 1) { e.preventDefault(); links[i + 1].focus(); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); (i ? links[i - 1] : input).focus(); }
      else if (e.key === 'Escape') { e.preventDefault(); input.focus(); }
    });
    var found = [];
    function draw() {
      list.textContent = ''; more.textContent = '';
      found = lookupFind(lookupQ);
      if (!lookupQ.trim()) { status.textContent = ''; list.hidden = true; return; }
      list.hidden = !found.length;
      status.textContent = found.length ? plural(found.length, 'match', 'matches') : 'No matches';
      found.slice(0, MAX).forEach(function (it) {
        var t = it.tool, k = it.term;
        add(list, h('li', null, h('a', { href: it.href, class: 'lookup-hit' },
          k ? slot(k, 'sm') : h('span', { class: 'mark-slot mark-slot--sm' }, h('span', { class: 'mark mark--sm mark--fb mark--tool', 'aria-hidden': 'true',
            'data-len': String(Math.min(monogram(t.n).length, 5)) }, monogram(t.n))),
          h('span', { class: 'lookup-text' }, h('span', { class: 'lookup-name' }, k ? D.V[k].l : t.n),
            h('span', { class: 'tiny muted' }, k
              ? capital(KIND_NAME[D.V[k].k] || D.V[k].k) + (D.V[k].sem ? ', domain format' : '') + ' · ' + (it.n ? plural(it.n, 'tool') : 'not seen in a mapped tool yet')
              : 'Tool · ' + t.c + ' · ' + toolKey(t))))));
      });
      if (found.length > MAX) { more.textContent = (found.length - MAX) + ' more matches: type more to narrow them down.'; }
      if (!found.length) {
        add(more, ['Nothing matches “' + lookupQ.trim() + '”. Try a format such as NetCDF, a data source such as ERA5, or a tool’s name, or ',
          h('a', { href: '#/vocabulary' }, 'browse the vocabulary'), '.']);
      }
    }
    draw();
    return h('form', { class: 'lookup', role: 'search', 'aria-label': 'Look up a format or tool',
      onsubmit: function (e) { e.preventDefault(); if (found.length) { location.hash = found[0].href; } } },
      h('label', { class: 'lookup-label', 'for': 'lookup' }, 'What do you have?'),
      h('p', { id: 'lookup-hint', class: 'small muted' }, 'A format, standard, data source or tool. Find what reads it, what writes it and what works with it, with the evidence.'),
      input, status, list, more);
  }

  // The method and the overall picture, shown on the About page.
  function dataSections() {
    var idx = D.raw, m = idx.methods || {};
    // Bridges: specific terms used in two or more mapped categories.
    var counts = {};
    D.mapped.forEach(function (c) {
      (D.byCat[c.n] || []).forEach(function (t) {
        t.plugs.forEach(function (k) { counts[k] = counts[k] || {}; counts[k][c.n] = (counts[k][c.n] || 0) + 1; });
      });
    });
    var multi = Object.keys(counts).filter(function (k) { return Object.keys(counts[k]).length >= 2; })
      .sort(function (a, b) { return D.df[b] - D.df[a]; }).slice(0, 8);
    var maxCell = 1;
    multi.forEach(function (k) { D.mapped.forEach(function (c) { maxCell = Math.max(maxCell, counts[k][c.n] || 0); }); });
    var bridges = h('section', { class: 'panel grow' },
      h('h2', null, 'Bridges between categories'),
      h('p', { class: 'small muted' }, 'Formats, standards and sources used in more than one mapped category, with the number of tools in each.'),
      multi.length ? h('div', { class: 'matrix', role: 'table', 'aria-label': 'Tools using each format, by category', style: '--cols:' + D.mapped.length },
        h('div', { class: 'matrix-row matrix-head', role: 'row' }, h('span', { role: 'columnheader' }, 'Shared by'),
          D.mapped.map(function (c) { return h('span', { role: 'columnheader' }, c.n); })),
        multi.map(function (k) {
          return h('div', { class: 'matrix-row', role: 'row' }, h('span', { role: 'rowheader' }, termName(k, null, { style: 'font-weight:500' })),
            D.mapped.map(function (c) {
              var n = counts[k][c.n] || 0;
              return h('span', { class: 'matrix-cell' + (n ? '' : ' zero'), role: 'cell' },
                bar(n / maxCell, 'green'), h('span', { class: 'num' }, n));
            }));
        })) : h('p', { class: 'small muted' }, 'Bridges appear once two or more categories are mapped.'));

    var mmax = Math.max(m.code || 0, m.dependency || 0, m.readme || 0, 1);
    var methodRow = function (label, n) {
      return h('div', { class: 'stack', style: 'gap:4px' },
        h('span', { class: 'meter-label', style: 'font-size:14px' }, h('span', null, label), h('span', { class: 'num' }, fmt(n))),
        bar(n / mmax, 'ink'));
    };
    var V = D.V, layers = {};
    Object.keys(V).forEach(function (k) { layers[V[k].layer] = (layers[V[k].layer] || 0) + 1; });
    var open = (idx.proposed || []).filter(function (p) { return p.status === 'open'; }).length;
    var how = h('section', { class: 'panel side' },
      h('h2', null, 'How the facts were found'),
      methodRow('Calls in the code', m.code || 0),
      methodRow('Dependency files', m.dependency || 0),
      methodRow('README text', m.readme || 0),
      h('div', { class: 'rule stack small', style: 'padding-top:12px;gap:6px' },
        h('span', null, 'Vocabulary: ', (idx.layers || []).map(function (l, i) {
          return [i ? ', ' : '', h('b', null, String(layers[l.id] || 0)), ' ', l.id === 'core' ? 'core terms' : 'in the ' + l.title.toLowerCase()];
        })),
        h('span', null, h('b', null, String(open)), ' AI-proposed terms awaiting review'),
        h('a', { class: 'btn', href: '#/vocabulary' }, 'Review the vocabulary')));
    return [strengthPanel(), h('div', { class: 'row-wrap' }, bridges, how)];
  }

  // How much the evidence shows for the links between tools, across everything mapped so far.
  function strengthPanel() {
    var s = linkStrength();
    var share = function (n) {
      if (!s.total) { return '–'; }
      var p = 100 * n / s.total;
      return (p > 0 && p < 1 ? p.toFixed(1) : Math.round(p)) + '%';
    };
    var top = function (terms, max) {
      return Object.keys(terms).sort(function (a, b) { return terms[b] - terms[a]; }).slice(0, max);
    };
    var names = function (keys) { return keys.map(function (k) { return D.V[k].l; }).join(', '); };
    var via = {}, detail = {};
    D.tiers.forEach(function (id) {
      via[id] = top(s.terms[id], id === 'names' ? 3 : 4);
      detail[id] = id === 'direct'
        ? 'Most depended on: ' + top(s.on, 3).map(function (i) { return D.tools[i].n; }).join(', ')
        : id === 'names'
        ? 'Through ' + names(via[id]) + ', with the same ' +
          Object.keys(s.profiles).map(function (p) { return (D.raw.profiles || {})[p] || p; }).join(' or ') + ' in both tools’ code'
        : (id === 'container' ? 'Mostly through ' : 'Through ') + names(via[id]);
    });
    var cats = D.mapped.map(function (c) { return c.n; });
    var label = s.total ? D.tiers.map(function (id) { return tierInfo(id).name + ': ' + share(s.n[id]); }).join(', ') : '';
    return h('section', { class: 'panel strength' },
      h('h2', null, 'How strong are the links between tools?'),
      h('p', { class: 'small muted' }, s.total
        ? fmt(s.total) + ' links: ' + (s.n.direct ? 'one tool declares the other’s package as a dependency, or ' : '') + 'one tool writes a format in its own code and another reads it in theirs. A shared format shows two tools could fit together, not that they do, so each link is labelled by how much the evidence shows, strongest first.' +
          (s.n.container * 2 > s.total ? ' Most (' + fmt(s.n.container) + ') only share a container format, which on its own says little about whether two tools fit.' : '')
        : 'No links yet: they appear once tools in the mapped categories write and read the same format in their code.'),
      s.total ? [
        h('div', { class: 'spectrum', role: 'img', 'aria-label': label }, D.tiers.map(function (id) {
          return s.n[id] ? h('span', { class: 'spectrum-seg fill ' + tierInfo(id).tone, style: 'flex-grow:' + s.n[id] }) : null;
        })),
        h('div', { class: 'tiers' }, D.tiers.map(function (id) {
          var ti = tierInfo(id);
          return h('div', { class: 'tier', title: ti.note },
            h('span', { class: 'tier-name' }, h('span', { class: 'swatch fill ' + ti.tone, 'aria-hidden': 'true' }), ti.name),
            h('span', { class: 'tier-share' }, share(s.n[id])),
            h('span', { class: 'tier-count' }, plural(s.n[id], 'link')),
            h('span', { class: 'small muted' }, ti.note),
            s.n[id] && (via[id].length || id === 'direct') ? h('span', { class: 'tier-via' },
              via[id].length ? h('span', { class: 'marks', 'aria-hidden': 'true' }, via[id].map(function (k) { return mark(k, 'sm'); })) : null,
              h('span', { class: 'tiny muted' }, detail[id])) : null);
        }))] : null,
      h('p', { class: 'tiny muted' }, 'Counted across the ' + plural(cats.length, 'mapped category', 'mapped categories') + ' (' + cats.join(', ') +
        '), and recounted whenever a category is added.'));
  }

  // ---------- category ----------
  function renderCategory(meta) {
    var ts = D.byCat[meta.n] || [];
    var st = catState[meta.slug] = catState[meta.slug] || { sub: 'all', q: '', limit: PAGE };
    var V = D.V;
    add(main, crumbs([{ label: meta.n }]));
    add(main, h('section', { class: 'page-head' },
      h('h1', null, meta.n),
      h('p', { title: 'The rest could not be cloned (moved, private or not a git host).' },
        ts.length + ' of ' + meta.total + ' catalog tools read' +
        (meta.mapped ? ' · read ' + snapshotText({ first: meta.mapped_from || meta.mapped, last: meta.mapped }) : '') +
        (meta.extracted && meta.extracted !== meta.mapped ? ' · claims extracted ' + fmtDay(meta.extracted) : ''))));

    var rd = {}, wr = {};
    ts.forEach(function (t) {
      t.reads.forEach(function (k) { rd[k] = (rd[k] || 0) + 1; });
      t.writes.forEach(function (k) { wr[k] = (wr[k] || 0) + 1; });
    });
    var tot = function (k) { return (rd[k] || 0) + (wr[k] || 0); };
    var fkeys = Object.keys(Object.assign({}, rd, wr)).sort(function (a, b) { return tot(b) - tot(a); }).slice(0, 8);
    var fmax = 1;
    fkeys.forEach(function (k) { fmax = Math.max(fmax, rd[k] || 0, wr[k] || 0); });
    // A bar that grows out from the centre line, leaving room for its count at the outer end.
    var dvBar = function (frac, color) {
      return h('span', { class: 'fill dv-fill ' + color, style: 'width:calc((100% - 3rem) * ' + Math.round(frac * 1000) / 1000 + ')' });
    };
    add(main, h('section', { class: 'section' },
      h('h2', null, 'Who reads and who writes'),
      h('p', { class: 'small muted' }, 'Number of tools, from calls in each tool’s own code.'),
      fkeys.length ? [h('div', { class: 'dv-head', 'aria-hidden': 'true' }, h('span', null, ''), h('span', null, 'reads'), h('span', null, 'writes'))].concat(fkeys.map(function (k) {
        return h('div', { class: 'dv' },
          h('span', { class: 'dv-name' }, slot(k), termLink(k)),
          h('span', { class: 'dv-left' }, h('span', { class: 'num small' }, rd[k] || 0), dvBar((rd[k] || 0) / fmax, 'blue')),
          h('span', { class: 'dv-right' }, dvBar((wr[k] || 0) / fmax, 'green'), h('span', { class: 'num small' }, wr[k] || 0)));
      })) : h('p', { class: 'small muted' }, 'No read or write calls found yet.')));

    // Tool list with a sub-category filter and search. Only the list re-renders on input, so focus stays put.
    var subCounts = {};
    ts.forEach(function (t) { subCounts[t.sc] = (subCounts[t.sc] || 0) + 1; });
    var listBox = h('div', { class: 'stack' });
    function drawList() {
      listBox.textContent = '';
      var q = st.q.trim().toLowerCase();
      var rows = ts.filter(function (t) { return st.sub === 'all' || t.sc === st.sub; })
        .filter(function (t) {
          if (!q) { return true; }
          var hay = (t.n + ' ' + t.d + ' ' + Array.from(t.plugs).map(function (k) { return V[k].l; }).join(' ')).toLowerCase();
          return hay.indexOf(q) >= 0;
        })
        .sort(function (a, b) { return (b.plugs.size - a.plugs.size) || (b.st - a.st); });
      add(listBox, h('span', { class: 'small muted', role: 'status' }, plural(rows.length, 'tool') + (rows.length > st.limit ? ', showing ' + st.limit : '')));
      if (rows.length) {
        add(listBox, h('div', { class: 'list' }, rows.slice(0, st.limit).map(function (t) {
          var keys = Array.from(t.plugs).sort(function (a, b) { return (D.df[a] || 0) - (D.df[b] || 0); });
          return h('a', { class: 'list-row', href: toolHref(t) },
            h('span', { class: 'stack', style: 'gap:0;min-width:0' }, h('span', { class: 'name' }, t.n),
              h('span', { class: 'small muted' }, t.sc)),
            h('span', { class: 'marks', title: keys.slice(0, 5).map(function (k) { return V[k].l; }).join(', ') },
              keys.slice(0, 5).map(function (k) { return mark(k, 'sm'); }),
              keys.length > 5 ? h('span', { class: 'marks-more' }, '+' + (keys.length - 5)) : null));
        })));
      }
      if (rows.length > st.limit) {
        add(listBox, h('button', { type: 'button', class: 'btn ghost', onclick: function () { st.limit += PAGE; drawList(); } }, 'Show more tools'));
      }
    }
    drawList();
    var search = h('input', { id: 'toolSearch', class: 'search', type: 'search', value: st.q, placeholder: 'Search name, format or description',
      'aria-label': 'Search tools in this category', oninput: function (e) { st.q = e.target.value; st.limit = PAGE; drawList(); } });
    var subs = Object.keys(subCounts).sort(function (a, b) { return subCounts[b] - subCounts[a]; });
    var filter = h('select', { class: 'search select', 'aria-label': 'Filter by sub-category',
      onchange: function (e) { st.sub = e.target.value; st.limit = PAGE; drawList(); } },
      h('option', { value: 'all', selected: st.sub === 'all' }, 'All sub-categories'),
      subs.map(function (sc) { return h('option', { value: sc, selected: st.sub === sc }, sc + ' (' + subCounts[sc] + ')'); }));
    add(main, h('section', { class: 'section' },
      h('h2', null, 'Tools'), h('div', { class: 'toolbar' }, search, filter), listBox));
  }

  // ---------- tool ----------
  function evidenceLink(t, c) {
    if (!c.f || !t.k) { return null; }
    var path = c.f.split('/').map(encodeURIComponent).join('/');
    var line = c.l ? '#L' + c.l : '';
    if (/^https:\/\/github\.com\//.test(t.u)) { return t.u.replace(/\/$/, '') + '/blob/' + t.k + '/' + path + line; }
    if (/gitlab/.test(t.u)) { return t.u.replace(/\/$/, '') + '/-/blob/' + t.k + '/' + path + line; }
    return null;
  }
  // "cf:air_temperature", "cf_conventions" -> "CF standard names: air_temperature · CF conventions"
  function profileText(entries, max) {
    var groups = {}, order = [];
    entries.forEach(function (e) {
      var i = e.indexOf(':'), id = i < 0 ? e : e.slice(0, i);
      if (!groups[id]) { groups[id] = []; order.push(id); }
      if (i >= 0) { groups[id].push(e.slice(i + 1)); }
    });
    var labels = D.raw.profiles || {};
    return order.map(function (id) {
      var names = groups[id], label = labels[id] || id;
      if (!names.length) { return label; }
      var shown = names.slice(0, max || 6).join(', ');
      return label + ': ' + shown + (names.length > (max || 6) ? ' +' + (names.length - (max || 6)) : '');
    }).join(' · ');
  }
  // ---------- corrections ----------
  // Pre-filled GitHub issue forms (docs/corrections.md), on Plug Map's own repository (`repo` in
  // index.json). An issue is a report for a maintainer; it changes nothing by itself. No repo, no links.
  var ROLE_VERB = { reads: 'reads', writes: 'writes', speaks: 'speaks', pulls: 'pulls data from', uses: 'uses' };
  var REPORT_NOTE = 'opens a GitHub issue for a maintainer to review; nothing on the map changes until they do';
  function issueUrl(template, params) {
    var q = ['template=' + encodeURIComponent(template)];
    Object.keys(params).forEach(function (k) { if (params[k]) { q.push(k + '=' + encodeURIComponent(params[k])); } });
    return D.raw.repo + '/issues/new?' + q.join('&');
  }
  function wrongClaimUrl(t, c) {
    return issueUrl('wrong-claim.yml', { title: '[claim] ' + t.n + ' ' + c.r + ' ' + c.i, tool: t.u, term: c.i, role: c.r,
      evidence: c.m === 'dependency' ? null : evidenceLink(t, c), commit: t.k });
  }
  function reportClaim(t, c) {
    if (!D.raw.repo) { return null; }
    return h('a', { class: 'report', href: wrongClaimUrl(t, c), target: '_blank', rel: 'noopener',
      title: 'Opens a pre-filled GitHub issue for a maintainer to review. Nothing on the map changes until they do.' },
      'Report a problem', h('span', { class: 'sr-only' }, ' with “' + t.n + ' ' + (ROLE_VERB[c.r] || c.r) + ' ' + (D.V[c.i] ? D.V[c.i].l : c.i) + '” (' + REPORT_NOTE + ')'),
      h('span', { 'aria-hidden': 'true' }, ' ↗'));
  }
  function reportMissing(t, hasClaims) {
    if (!D.raw.repo) { return null; }
    return h('section', { class: 'section' },
      h('h2', null, 'Something wrong or missing?'),
      h('p', { class: 'small muted' }, (hasClaims ? 'Each claim above has a “Report a problem” link, and the link below is for something this tool reads, writes, speaks or pulls that the map doesn’t show. '
        : 'If this tool reads, writes, speaks or pulls something the map doesn’t show, report it below. ') +
        'Both open a pre-filled GitHub issue for a maintainer to review. The map doesn’t change by itself: if the report holds up, the vocabulary or the rules are fixed and the change shows on the next re-map.'),
      h('a', { class: 'btn ghost', href: issueUrl('missing-plug.yml', { title: '[missing] ' + t.n, tool: t.u }), target: '_blank', rel: 'noopener' },
        'Report a missing plug for ' + t.n, h('span', { class: 'sr-only' }, ' (' + REPORT_NOTE + ')'), h('span', { 'aria-hidden': 'true' }, '\u00a0↗')));
  }

  function evidence(t, c) {
    var where = c.f ? c.f + (c.l ? ':' + c.l : '') : '';
    var href = evidenceLink(t, c);
    var more = c.n > 1 ? '  (' + c.n + ' places)' : '';
    return h('span', { class: 'ev' },
      where ? [href ? h('a', { href: href, target: '_blank', rel: 'noopener' }, where) : where, '  '] : null,
      c.e, more);
  }
  function renderTool(t) {
    var V = D.V, meta = D.raw.cats.find(function (c) { return c.n === t.c; });
    add(main, crumbs([{ label: t.c, href: meta ? catHref(meta.slug) : '#/' }, { label: t.n }]));
    add(main, h('section', { class: 'page-head' },
      h('h1', null, t.n),
      t.d ? h('p', null, t.d) : null,
      h('div', { class: 'facts' },
        h('a', { href: t.u, target: '_blank', rel: 'noopener' }, 'Repository'),
        h('span', null, plural(t.st, 'star')),
        t.a ? h('span', null, 'last commit ' + t.a) : null,
        t.p ? h('span', { class: 'mono tiny', title: 'Package-URL' + (t.pb ? ' (' + t.pb + ')' : '') + (t.k ? ', read at ' + t.k.slice(0, 10) : '') }, t.p) : null)));

    var methodLabel = { code: 'code', dependency: 'dependency', readme: 'README' };
    var byItem = {};
    t.cl.forEach(function (c) {
      if (!V[c.i]) { return; }
      var e = byItem[c.i] = byItem[c.i] || { roles: {}, methods: {}, other: null };
      e.methods[methodLabel[c.m] || c.m] = true;
      if (c.m === 'code') { if (!e.roles[c.r] || (e.roles[c.r].x && !c.x)) { e.roles[c.r] = c; } } else if (!e.other) { e.other = c; }
    });
    var order = [['reads', 'Reads'], ['writes', 'Writes'], ['speaks', 'Speaks'], ['pulls', 'Pulls data from'], ['uses', 'Also uses']];
    var rank = function (k) { return D.spec(k) ? 0 : 1; };
    var groups = order.map(function (o) {
      var role = o[0];
      var keys = Object.keys(byItem).filter(function (k) {
        return role === 'uses' ? Object.keys(byItem[k].roles).length === 0 : !!byItem[k].roles[role];
      }).sort(function (a, b) { return (rank(a) - rank(b)) || ((D.df[a] || 0) - (D.df[b] || 0)); });
      if (!keys.length) { return null; }
      return h('div', { class: 'section', style: 'gap:0' },
        h('h2', null, o[1]),
        keys.map(function (k) {
          var c = role === 'uses' ? byItem[k].other : byItem[k].roles[role];
          return h('div', { class: 'claim', title: 'Found in ' + Object.keys(byItem[k].methods).join(', ') }, mark(k),
            h('div', { class: 'claim-body' },
              h('span', { class: 'claim-head' }, termLink(k, { class: 'label' }),
                c.x ? h('span', { class: 'tag aux', title: 'Not counted as a direction: the call is not in the tool’s own code' }, 'only in ' + c.x) : null,
                reportClaim(t, c)),
              evidence(t, c),
              c.pf ? h('span', { class: 'ev', title: 'Variable names and conventions in the code of the files that make this call' },
                'In files with this call: ' + profileText(c.pf)) : null));
        }));
    }).filter(Boolean);
    var left = h('section', { class: 'grow stack', style: 'gap:40px' },
      groups.length ? groups : h('p', { class: 'muted' }, 'No formats, protocols or data sources detected yet for this tool. That usually means the vocabulary doesn’t cover what it uses yet; see Vocabulary.'),
      reportMissing(t, groups.length > 0));

    // A link is a declared dependency (the dependency is upstream) or a shared format with the
    // direction found in code; its tier comes with it from data/links.json. Strongest tier first, then
    // rarer formats, then more stars.
    // Remaining ties keep a fixed order: by this tool's first claim behind the link, then catalog order.
    function neighbours(links, upstream) {
      return links.map(function (l) {
        var mine = function (v) { return upstream ? v.rc : v.wc; };  // this tool's claim for the term
        var terms = l.terms.slice().sort(function (a, b) { return mine(a) - mine(b); });
        var e = { u: upstream ? l.w : l.r, l: l, tier: l.tier, rank: l.rank, w: 0, shared: [], named: {}, won: {}, first: terms.length ? mine(terms[0]) : -1 };
        terms.forEach(function (v) {
          e.w += D.idf[v.k] || 0;
          if (earned(l.tier, v)) { e.won[v.k] = true; }
          if (v.shared.length) { e.named[v.k] = true; e.shared = e.shared.concat(v.shared); }
        });
        // Name the formats that earned the label first, then domain formats, then ones with shared
        // names (the tier order), then rarer ones.
        var key = function (x) { return e.won[x] ? 0 : D.sem(x) ? 1 : e.named[x] ? 2 : 3; };
        e.keys = terms.map(function (v) { return v.k; })
          .sort(function (a, b) { return (key(a) - key(b)) || ((D.idf[b] || 0) - (D.idf[a] || 0)); });
        e.via = e.keys.map(function (x) { return V[x].l; });
        return e;
      }).sort(function (a, b) {
        return (a.rank - b.rank) || (b.w - a.w) || (b.u.st - a.u.st) || (a.first - b.first) || (a.u.idx - b.u.idx);
      });
    }
    // verb: what the other tool does with a shared format; depVerb: what a direct link says about it.
    function side(title, note, verb, depVerb, list, none) {
      var counts = {}, rows = [], last = null;
      list.forEach(function (e) { counts[e.tier] = (counts[e.tier] || 0) + 1; });
      // Grouped under the label each link earned, so the label is said once per group, not on every row.
      list.slice(0, 5).forEach(function (e) {
        if (e.tier !== last) {
          var ti = tierInfo(e.tier);
          last = e.tier;
          rows.push(h('h3', { class: 'nb-tier', title: ti.note },
            h('span', { class: 'swatch fill ' + ti.tone, 'aria-hidden': 'true' }), ti.name, h('span', { class: 'chip-count' }, counts[e.tier])));
        }
        var formats = e.via.length ? verb + ' ' + e.via.slice(0, 3).join(', ') : '';
        var what = e.tier === 'direct'
          ? [depVerb, depScope(e.l), formats ? 'also ' + formats : ''].filter(Boolean).join(' · ')
          : formats || tierInfo(e.tier).name;
        rows.push(h('a', { class: 'nb', href: toolHref(e.u) }, h('span', { class: 'name' }, e.u.n),
          h('span', { class: 'nb-via' }, e.keys.length ? h('span', { class: 'marks', 'aria-hidden': 'true' }, e.keys.slice(0, 3).map(function (k) { return mark(k, 'sm'); })) : null,
            h('span', { class: 'tiny muted' }, what + ' · ' + e.u.c)),
          e.shared.length ? h('span', { class: 'tiny' }, 'Same ' + profileText(e.shared, 3)) : null));
        // The manifest line behind a direct link, outside the row's link to the tool page.
        if (e.tier === 'direct') { rows.push(depEvidence(e.l, 'tiny nb-ev', true)); }
      });
      return h('section', { class: 'section', style: 'gap:4px' },
        h('h2', null, title),
        h('p', { class: 'small muted' }, note),
        list.length ? rows : h('span', { class: 'small muted' }, none),
        list.length > 5 ? h('span', { class: 'tiny muted', style: 'padding-top:6px' }, (list.length - 5) + ' more') : null);
    }
    var right = h('aside', { class: 'side stack', style: 'gap:40px' },
      side('Upstream', 'Tools this one builds on, or that write a format it reads. Sharing a format doesn’t show that the files fit.', 'writes', 'is a dependency of this tool',
        neighbours(t.up, true), 'None found yet.'),
      side('Downstream', 'Tools that build on this one, or read a format it writes. Sharing a format doesn’t show that the files fit.', 'reads', 'depends on this tool',
        neighbours(t.down, false), 'None found yet.'));
    add(main, h('div', { class: 'row-wrap', style: 'gap:56px' }, left, right));
  }

  // ---------- term ----------
  // A list that grows in steps: the first `first` items, then a button for `step` more. Focus moves
  // to the first new row, so a keyboard user carries on where the list grew.
  // `noun` is singular: 'tool' or 'link'.
  function growList(items, row, first, step, noun) {
    var list = h('div', { class: 'rows' }), shown = 0;
    var btn = h('button', { type: 'button', class: 'btn ghost', onclick: function () { more(true); } });
    var box = h('div', { class: 'stack', style: 'gap:12px' }, list);
    function more(focus) {
      var next = items.slice(shown, shown + (shown ? step : first)), firstEl = null;
      next.forEach(function (it) { var el = row(it); firstEl = firstEl || el; add(list, el); });
      shown += next.length;
      var left = items.length - shown;
      if (left > step) { btn.textContent = 'Show ' + fmt(step) + ' more ' + noun + 's (' + fmt(left) + ' not shown)'; }
      else if (left > 1) { btn.textContent = 'Show the other ' + left + ' ' + noun + 's'; }
      else if (left === 1) { btn.textContent = 'Show the last ' + noun; }
      if (left > 0 && !btn.parentNode) { add(box, btn); }
      if (left <= 0 && btn.parentNode) { btn.parentNode.removeChild(btn); }
      var a = focus && firstEl && firstEl.querySelector('a');
      if (a) { a.focus(); }
    }
    more(false);
    return box;
  }
  // One tool's claim about the term: the tool, its category, and the evidence line.
  function toolRow(t, c, tag) {
    return h('div', { class: 'trow' },
      h('span', { class: 'trow-head' }, h('a', { class: 'name', href: toolHref(t) }, t.n),
        h('span', { class: 'small muted' }, t.c), tag || null, reportClaim(t, c)),
      evidence(t, c));
  }
  function byStars(a, b) { return (b.t.st - a.t.st) || a.t.n.localeCompare(b.t.n); }
  function capital(s) { return s.charAt(0).toUpperCase() + s.slice(1); }

  function renderTerm(k) {
    var V = D.V, term = V[k];
    if (!term) {
      add(main, crumbs([{ label: 'Vocabulary', href: '#/vocabulary' }, { label: 'Not found' }]));
      add(main, h('section', { class: 'page-head' },
        h('h1', null, 'Term not found'),
        h('p', null, 'The vocabulary has no term with the id “' + k + '”. It may have been renamed, or the link may be mistyped.'),
        h('a', { class: 'btn', href: '#/vocabulary' }, 'Browse the vocabulary')));
      return;
    }
    var rows = D.byTerm[k] || [], tools = {}, perCat = {}, coded = {};
    rows.forEach(function (r) {
      if (!tools[r.t.idx]) { tools[r.t.idx] = r.t; perCat[r.t.c] = (perCat[r.t.c] || 0) + 1; }
      if (r.c.m === 'code') { coded[r.t.idx] = true; }
    });
    var nTools = Object.keys(tools).length;
    var cats = Object.keys(perCat).sort(function (a, b) { return perCat[b] - perCat[a]; });
    var what = term.k === 'generic'
      ? 'A general format: too common to say much about two tools fitting together, so it is shown on tool pages but makes no links.'
      : term.sem ? 'A domain format: it fixes what the data means, not only how it is stored, so two tools that share it are more likely to fit together.'
      : (term.k === 'format' || term.k === 'ecosystem') ? 'Not marked as a domain format. Tools that share it could fit together, but the format alone doesn’t show that the contents line up.'
      : null;
    add(main, crumbs([{ label: 'Vocabulary', href: '#/vocabulary' }, { label: term.l }]));
    add(main, h('section', { class: 'page-head' },
      h('div', { class: 'term-title' }, mark(k, 'lg'), h('h1', null, term.l)),
      h('div', { class: 'facts' },
        h('span', null, capital(KIND_NAME[term.k] || term.k)),
        h('span', null, term.layer === 'core' ? 'core vocabulary' : layerName(k)),
        term.sem ? h('span', null, 'domain format') : null,
        h('span', { class: 'mono tiny' }, k)),
      what ? h('p', null, what) : null,
      h('p', { class: 'small' }, nTools
        ? [plural(nTools, 'tool') + ' with a claim about it: ', cats.map(function (c, i) {
          var meta = D.raw.cats.find(function (x) { return x.n === c; });
          return [i ? ', ' : '', meta ? h('a', { href: catHref(meta.slug) }, c) : c, ' (' + perCat[c] + ')'];
        })]
        : 'Not seen in any mapped tool yet.')));

    // Who does what with it. Direction comes from calls in each tool's own code; calls found only in
    // tests or examples are listed apart and don't count, as on the tool page.
    var sections = [['reads', 'Reads it'], ['writes', 'Writes it'], ['speaks', 'Speaks it'], ['pulls', 'Pulls data from it']].map(function (o) {
      var own = rows.filter(function (r) { return r.c.m === 'code' && r.c.r === o[0] && !r.c.x; }).sort(byStars);
      var aux = rows.filter(function (r) { return r.c.m === 'code' && r.c.r === o[0] && r.c.x; }).sort(byStars);
      if (!own.length && !aux.length) { return null; }
      return h('section', { class: 'section' },
        h('h2', null, o[1]),
        h('p', { class: 'small muted' }, own.length ? plural(own.length, 'tool') + ', from calls in each tool’s own code.' : 'No tool does this in its own code.'),
        own.length ? growList(own, function (r) { return toolRow(r.t, r.c); }, 10, 50, 'tool') : null,
        aux.length ? [
          h('h3', { class: 'nb-tier' }, 'Only in tests or examples', h('span', { class: 'chip-count' }, aux.length)),
          h('p', { class: 'tiny muted' }, 'Not counted as a direction: the call is not in the tool’s own code.'),
          growList(aux, function (r) { return toolRow(r.t, r.c, h('span', { class: 'tag aux' }, 'only in ' + r.c.x)); }, 5, 50, 'tool')] : null);
    }).filter(Boolean);
    // Tools that only name it, in a dependency file or the README: the first such claim, as on the tool page.
    var mentions = [], seen = {};
    rows.forEach(function (r) {
      if (r.c.m !== 'code' && !coded[r.t.idx] && !seen[r.t.idx]) { seen[r.t.idx] = true; mentions.push(r); }
    });
    mentions.sort(byStars);
    if (mentions.length) {
      sections.push(h('section', { class: 'section' },
        h('h2', null, 'Only mentions it'),
        h('p', { class: 'small muted' }, plural(mentions.length, 'tool') + ' name it in a dependency file or the README, with no read or write call found. That says they use it, not in which direction.'),
        growList(mentions, function (r) { return toolRow(r.t, r.c, h('span', { class: 'tag' }, r.c.m === 'readme' ? 'README' : r.c.m)); }, 10, 50, 'tool')));
    }
    add(main, h('div', { class: 'stack', style: 'gap:40px' }, sections.length ? sections
      : h('p', { class: 'muted' }, 'No mapped tool has a claim about this term yet.'),
      sections.length && D.raw.repo ? h('p', { class: 'tiny muted' }, '“Report a problem” ' + REPORT_NOTE + '.') : null));
    var convs = termConverters(k);
    if (convs) { add(main, convs); }
    var through = termLinks(k);
    if (through) { add(main, through); }
  }

  // ---------- converters ----------
  var CONV_NOTE = 'Tools that read one format and write another in their own code, so they could turn one into the other. ' +
    'Both calls are in the tool, but they may belong to different features: check the two evidence lines.';
  // One format pair: from -> to, the number of tools, and each tool with the read and the write behind it.
  function convBlock(p, headTag) {
    return h('div', { class: 'conv' },
      h(headTag || 'div', { class: 'conv-head' }, termName(p.a, 'sm'),
        h('span', { class: 'conv-arrow', 'aria-hidden': 'true' }, '→'), h('span', { class: 'sr-only' }, ' to '),
        termName(p.b, 'sm'), h('span', { class: 'chip-count' }, plural(p.items.length, 'tool'))),
      growList(p.items, function (it) {
        var rc = it.t.cl[it.rc], wc = it.t.cl[it.wc];
        return h('div', { class: 'trow' },
          h('span', { class: 'trow-head' }, h('a', { class: 'name', href: toolHref(it.t) }, it.t.n),
            h('span', { class: 'small muted' }, it.t.c),
            rc.f && rc.f === wc.f ? h('span', { class: 'tag', title: 'The read and the write shown are in the same file' }, 'same file') : null),
          h('span', { class: 'ev-line' }, h('span', { class: 'ev-role' }, 'reads'), evidence(it.t, rc)),
          h('span', { class: 'ev-line' }, h('span', { class: 'ev-role' }, 'writes'), evidence(it.t, wc)));
      }, 3, 50, 'tool'));
  }
  function termConverters(k) {
    var from = D.convFrom[k] || [], into = D.convTo[k] || [];
    if (!from.length && !into.length) { return null; }
    var label = D.V[k].l;
    return h('section', { class: 'section' },
      h('h2', null, 'Converters'),
      h('p', { class: 'small muted' }, CONV_NOTE, ' ', h('a', { href: '#/converters' }, 'All format pairs')),
      from.length ? [h('h3', { class: 'nb-tier' }, 'Read ' + label + ', write another format', h('span', { class: 'chip-count' }, from.length)),
        h('div', { class: 'rows' }, from.map(function (p) { return convBlock(p); }))] : null,
      into.length ? [h('h3', { class: 'nb-tier' }, 'Read another format, write ' + label, h('span', { class: 'chip-count' }, into.length)),
        h('div', { class: 'rows' }, into.map(function (p) { return convBlock(p); }))] : null);
  }
  function renderConverters() {
    var V = D.V;
    add(main, crumbs([{ label: 'Converters' }]));
    add(main, h('section', { class: 'page-head' },
      h('h1', null, 'Converters'),
      h('p', null, CONV_NOTE),
      h('p', { class: 'small' }, 'Specific formats only: general ones such as CSV and JSON are left out, and calls found only in tests or examples don’t count, the same rules as for links between tools.')));
    var listBox = h('div', { class: 'stack', style: 'gap:12px' });
    function draw() {
      listBox.textContent = '';
      var q = convQ.trim().toLowerCase();
      var rows = D.conv.filter(function (p) {
        if (!q) { return true; }
        var hay = [p.a, p.b, V[p.a].l, V[p.b].l].concat(p.items.map(function (it) { return it.t.n; })).join(' ').toLowerCase();
        return hay.indexOf(q) >= 0;
      });
      add(listBox, h('span', { class: 'small muted', role: 'status' }, (q ? rows.length + ' of ' : '') + plural(D.conv.length, 'format pair')));
      if (rows.length) { add(listBox, growList(rows, function (p) { return convBlock(p, 'h3'); }, 20, 20, 'pair')); }
    }
    draw();
    var input = h('input', { id: 'convFilter', class: 'search', type: 'search', value: convQ, placeholder: 'e.g. NetCDF, MATPOWER or a tool name',
      oninput: function (e) { convQ = e.target.value; draw(); } });
    add(main, h('section', { class: 'section' },
      h('h2', null, 'Format pairs'),
      h('p', { class: 'small muted' }, 'Most tools first. Each tool links to its page and to the two lines of code behind the pair.'),
      h('div', { class: 'toolbar' }, h('label', { class: 'sr-only', 'for': 'convFilter' }, 'Filter format pairs by format or tool'), input),
      listBox));
  }

  // Links between tools that run through a term, strongest label first, then rarer formats, then stars.
  function termLinks(k) {
    var V = D.V, term = V[k];
    var all = D.links.filter(function (l) { return l.terms.some(function (v) { return v.k === k; }); });
    if (!all.length) { return null; }
    var weight = function (l) { return l.terms.reduce(function (s, v) { return s + (D.idf[v.k] || 0); }, 0); };
    all.forEach(function (l) { l.weight = weight(l); });
    all.sort(function (a, b) {
      return (a.rank - b.rank) || (b.weight - a.weight) || ((b.w.st + b.r.st) - (a.w.st + a.r.st)) || (a.w.idx - b.w.idx) || (a.r.idx - b.r.idx);
    });
    function row(l) {
      var v = l.terms.filter(function (x) { return x.k === k; })[0];
      var others = l.terms.filter(function (x) { return x.k !== k; });
      var by = l.terms.filter(function (x) { return earned(l.tier, x); }).map(function (x) { return V[x.k].l; });
      return h('div', { class: 'trow' },
        h('span', { class: 'trow-head' },
          h('a', { class: 'name', href: toolHref(l.w) }, l.w.n),
          h('span', { 'aria-hidden': 'true' }, '→'), h('span', { class: 'sr-only' }, ' writes it for '),
          h('a', { class: 'name', href: toolHref(l.r) }, l.r.n),
          h('span', { class: 'small muted' }, l.w.c === l.r.c ? l.w.c : l.w.c + ' → ' + l.r.c)),
        l.w.cl[v.wc] ? h('span', { class: 'ev-line' }, h('span', { class: 'ev-role' }, 'writes'), evidence(l.w, l.w.cl[v.wc])) : null,
        l.r.cl[v.rc] ? h('span', { class: 'ev-line' }, h('span', { class: 'ev-role' }, 'reads'), evidence(l.r, l.r.cl[v.rc])) : null,
        v.shared.length ? h('span', { class: 'tiny' }, 'Same ' + profileText(v.shared, 3)) : null,
        // A direct link earned its label from a manifest: show that line instead of naming formats.
        l.tier === 'direct' ? h('span', { class: 'ev-line' }, h('span', { class: 'ev-role' }, 'uses'), depEvidence(l)) : null,
        others.length ? h('span', { class: 'tiny muted' }, 'Also shared: ' + others.map(function (x) { return V[x.k].l; }).join(', ') +
          (earned(l.tier, v) || l.tier === 'direct' ? '' : '. Labelled “' + tierInfo(l.tier).name + '” because of ' + by.join(', '))) : null);
    }
    var groups = D.tiers.map(function (id) {
      var list = all.filter(function (l) { return l.tier === id; });
      if (!list.length) { return null; }
      var ti = tierInfo(id);
      return h('div', { class: 'stack', style: 'gap:4px' },
        h('h3', { class: 'nb-tier' }, h('span', { class: 'swatch fill ' + ti.tone, 'aria-hidden': 'true' }), ti.name, h('span', { class: 'chip-count' }, fmt(list.length))),
        h('p', { class: 'tiny muted' }, ti.note),
        growList(list, row, 5, 50, 'link'));
    }).filter(Boolean);
    return h('section', { class: 'section' },
      h('h2', null, 'Links through ' + term.l),
      h('p', { class: 'small muted' }, plural(all.length, 'link') + ': one tool writes ' + term.l + ' in its own code and another reads it in theirs. ' +
        'A link is labelled by the strongest evidence for the pair, which can come from another format the two tools also share, or from one declaring the other as a dependency; the row says so when it does.'),
      groups);
  }

  // ---------- vocabulary ----------
  function renderVocab() {
    var V = D.V, idx = D.raw, props = idx.proposed || [];
    add(main, crumbs([{ label: 'Vocabulary' }]));
    add(main, h('section', { class: 'page-head' },
      h('h1', null, 'Vocabulary'),
      h('p', null, 'What Plug Map can recognise, kept as data files instead of code. The core layer applies to every category; packs add terms for one group of categories. New terms arrive as proposals and are added after a person reviews them.')));

    var counts = { open: 0, accepted: 0, rejected: 0 };
    props.forEach(function (p) { counts[p.status] = (counts[p.status] || 0) + 1; });
    var sorted = props.slice().sort(function (a, b) {
      var o = { open: 0, accepted: 1, rejected: 2 };
      return (o[a.status] - o[b.status]) || a.n.localeCompare(b.n);
    });
    add(main, h('section', { class: 'panel', style: 'gap:6px' },
      h('div', { class: 'head-row' }, h('h2', null, 'Proposed by AI · awaiting review'),
        h('span', { class: 'small muted' }, counts.open + ' open · ' + counts.accepted + ' accepted · ' + counts.rejected + ' rejected')),
      h('p', { class: 'small muted' }, 'Terms an AI reader found in READMEs that the vocabulary doesn’t cover. Each carries a quote that was checked word for word against the README.'),
      h('div', { class: 'howto' }, 'To review: edit ', h('code', null, 'vocab/proposals.yml'),
        '. To accept a term, add it with its patterns to ', h('code', null, 'vocab/core.yml'), ' or a pack and set ',
        h('code', null, 'status: accepted'), '; otherwise set ', h('code', null, 'status: rejected'),
        '. Then run ', h('code', null, 'python -m plugmap validate'), ' and ', h('code', null, 'python -m plugmap site'), '.'),
      sorted.length ? sorted.map(function (p) {
        var found = [p.from].concat(p.also || []).filter(Boolean);
        return h('div', { class: 'prop' },
          h('span', { class: 'prop-head' }, h('span', { class: 'label' }, p.n),
            h('span', { class: 'badge ' + p.status }, p.status.toUpperCase()),
            p.k ? h('span', { class: 'tag' }, p.k) : null,
            h('span', { class: 'small muted' }, (p.r === 'builds-on' ? 'builds on it' : p.r) + ' · found in ' + found.join(', '))),
          p.q ? h('span', { class: 'quote' }, '“' + p.q + '”') : null,
          p.by ? h('span', { class: 'tiny muted mono' }, p.by) : null);
      }) : h('p', { class: 'small muted' }, 'No proposals yet. Run python -m plugmap propose --category "…".')));

    add(main, h('div', { class: 'trio', style: 'grid-template-columns:repeat(auto-fit,minmax(300px,1fr))' },
      (idx.layers || []).map(function (l) {
        var keys = Object.keys(V).filter(function (k) { return V[k].layer === l.id; })
          .sort(function (a, b) { return ((D.anyCount[b] || 0) - (D.anyCount[a] || 0)) || V[a].l.localeCompare(V[b].l); });
        var unused = keys.filter(function (k) { return !D.anyCount[k]; }).length;
        return h('section', { class: 'panel', style: 'gap:4px' },
          h('h2', null, l.title),
          h('span', { class: 'mono tiny muted', style: 'margin-top:-4px' }, l.file),
          l.used_by ? h('span', { class: 'tiny muted', style: 'margin-bottom:6px' }, 'Applied to: ' + (l.used_by.join(', ') || 'no category yet')) : null,
          h('span', { class: 'tiny muted', style: 'margin-bottom:6px' }, keys.length + ' terms · ' + unused + ' not seen in any mapped tool yet'),
          keys.map(function (k) {
            var n = D.anyCount[k] || 0;
            return h('span', { class: 'term' + (n ? '' : ' unseen') }, termName(k, 'sm', { class: n ? null : 'zero' }),
              h('span', { class: 'tiny muted' }, KIND_NAME[V[k].k] || V[k].k),
              h('span', { class: 'num' }, plural(n, 'tool')));
          }));
      })));
  }

  // ---------- about ----------
  // Domain formats by layer, from the vocabulary (`semantic: true`), e.g. "PyPSA network format (energy pack)".
  function semList() {
    var byLayer = {};
    Object.keys(D.V).forEach(function (k) { if (D.sem(k)) { (byLayer[layerName(k)] = byLayer[layerName(k)] || []).push(D.V[k].l); } });
    var out = Object.keys(byLayer).map(function (l) { return byLayer[l].sort().join(', ') + ' (' + l + ')'; });
    return out.length ? out.join('; ') : 'none yet';
  }

  // ---------- about: accuracy ----------
  // Numbers from site/data/accuracy.json, a copy of data/accuracy.json made by `plugmap site` (D.acc,
  // null when there is none). Nothing here is typed in by hand: counts, intervals and the number of
  // verdicts a person has confirmed all come from that file. Method: docs/accuracy.md.
  function pct(x) { return (Math.round(x * 1000) / 10) + '%'; }
  function interval(w) { return w ? (Math.round(w[0] * 1000) / 10) + '–' + pct(w[1]) : '–'; }
  function accStratum(id) { return D.acc && D.acc.strata && D.acc.strata[id]; }
  // "50 of 1,835" or "all 20": how much of the population was checked.
  function accSampled(s) { return s.sample_size >= s.population ? 'all ' + fmt(s.population) : fmt(s.population); }
  var ACC_LABEL = {
    'claims-code': 'Code claims (a read or write call in the tool’s own code)',
    'claims-dependency': 'Dependency claims',
    'claims-readme': 'README claims',
    'claims-code-nonmain': 'Calls found only in tests or examples (real I/O; not counted on the site)',
    'links-deps': 'Links: ' + tierInfo('direct').name
  };
  function accLabel(id, s) {
    var m = /^links-(.+)$/.exec(id);
    return ACC_LABEL[id] || (m && TIER[m[1]] ? 'Links: ' + TIER[m[1]].name : s.label || id);
  }
  function accTable(caption, head, rows) {
    return h('div', { class: 'table-wrap' }, h('table', { class: 'acc-table' },
      h('caption', null, caption),
      h('thead', null, h('tr', null, head.map(function (c, i) { return h('th', { scope: 'col', class: i ? 'num' : null }, c); }))),
      h('tbody', null, rows.map(function (r) {
        return h('tr', null, r.map(function (c, i) { return i ? h('td', { class: 'num' }, c) : h('th', { scope: 'row' }, c); }));
      }))));
  }
  // What the About page says about each tier, in the order of `tiers`.
  function aboutTier(id) {
    if (id === 'direct') {
      var d = accStratum('links-deps'), sc = d && d.by_scope;
      var used = sc && sc.runtime && sc.optional ? [sc.runtime.fit.fits + sc.optional.fit.fits, sc.runtime.n_checked + sc.optional.n_checked] : null;
      return 'one tool’s manifest lists the other’s package as a dependency it needs to run or for an optional feature; dependencies only for tests, docs or tooling don’t count. The strongest sign, though a declared dependency can go unused' +
        (used ? ': in the checked sample, ' + used[0] + ' of ' + used[1] + ' runtime or optional dependencies were imported in the dependent tool’s main code.' : '.') +
        (d && d.import_ok && d.import_ok.n ? ' Each link also says whether the dependent imports the package, found by reading its code; in the checked sample, that was right for ' + d.import_ok.k + ' of ' + d.import_ok.n + ' links.' : '');
    }
    if (id === 'domain') { return 'a format that fixes what the data means, not only how it is stored. Each vocabulary pack marks its own. Marked so far: ' + semList() + '.'; }
    if (id === 'names') { return 'a container format, and both tools’ code names the same variables in the files that read and write it (see below). Weak evidence: in a checked sample it rarely meant the files match.'; }
    if (id === 'container') { return 'a shared container such as NetCDF, HDF5, Parquet or GeoPackage. Two tools can both use one and still name, scale or grid the data differently. Most links are of this kind today.'; }
    return tierInfo(id).note;
  }
  // What the sample found for shared variable names, for the About page.
  function namesFinding() {
    var s = accStratum('links-names'), f = s && s.fit;
    if (!f) { return 'It was meant as a sign that two tools’ files match, so these links rank above a container format only, but below domain formats.'; }
    return 'It was meant as a sign that two tools’ files match. In the checked sample it rarely was: of ' + plural(s.n_checked, 'such link', 'such links') +
      ', ' + f.fits + ' fit, ' + f.partly + ' fit partly and ' + f.no + ' didn’t. Short names such as t2m are shared by very different data (hourly ERA5, monthly means, weather forecasts), and where the files did match, the writer had saved a weather download the reader could fetch for itself: a shared data source more than one tool feeding another. So these links rank below domain formats, just above a container format only.';
  }
  function accuracySection() {
    var A = D.acc;
    if (!A || !A.strata) { return null; }
    // Claims as the file orders them, then links in tier order, strongest first.
    var linkIds = D.tiers.map(function (id) { return id === 'direct' ? 'links-deps' : 'links-' + id; });
    var order = (A.order || []).filter(function (id) { return A.strata[id] && !/^links-/.test(id); })
      .concat(linkIds.filter(function (id) { return A.strata[id]; }))
      .concat((A.order || []).filter(function (id) { return A.strata[id] && /^links-/.test(id) && linkIds.indexOf(id) < 0; }));
    var M = A.checked || 0, conf = A.confirmed_by_person || 0, smp = A.sample || {};
    var repo = D.raw.repo;
    // The data a sample was drawn from, per category: a read date (older files) or {read, extracted}.
    // Compared as "read extracted" pairs, so a re-extraction from the same commits counts as newer data.
    var uniq = function (d, i, a) { return a.indexOf(d) === i; };
    var dayPair = function (read, ex) {
      return fmtDay(read) + (ex && ex !== read ? ', extracted ' + fmtDay(ex) : '');
    };
    var snap = smp.data_snapshot || {};
    var sampleOn = Object.keys(snap).map(function (k) {
      var d = snap[k];
      return typeof d === 'string' ? d + ' ' : (d && d.read || '') + ' ' + (d && d.extracted || '');
    }).filter(uniq).sort();
    var siteOn = D.mapped.map(function (c) { return (c.mapped || '') + ' ' + (c.extracted || ''); })
      .filter(function (d) { return d.trim(); }).filter(uniq).sort();
    var newer = siteOn.join() !== sampleOn.join();
    var onDays = function (pairs) { return pairs.map(function (d) { var p = d.split(' '); return dayPair(p[0], p[1]); }).join('; '); };
    var ref = function (path, label, text) {
      return repo ? h('a', { href: repo + path, target: '_blank', rel: 'noopener' }, label) : h('code', null, text);
    };

    // Is the data right as stated? One row per stratum, in the order of the file.
    var precision = order.map(function (id) {
      var s = A.strata[id];
      return [accLabel(id, s), accSampled(s), s.n_correct + ' of ' + s.n_checked,
        s.n_checked ? pct(s.n_correct / s.n_checked) : '–', interval(s.wilson95), s.confirmed_by_person + ' of ' + s.n_checked];
    });
    // Do linked tools fit? Format links in tier order; direct dependencies apart, by scope.
    var fitIds = D.tiers.filter(function (id) { return id !== 'direct' && accStratum('links-' + id) && accStratum('links-' + id).fit; });
    var unknown = fitIds.some(function (id) { return accStratum('links-' + id).fit.unknown; });
    var fitRows = fitIds.map(function (id) {
      var s = accStratum('links-' + id), f = s.fit;
      return [tierInfo(id).name, s.n_checked + (s.sample_size >= s.population ? ' (all)' : ' of ' + fmt(s.population)),
        f.fits, f.partly, f.format_only || 0, f.no].concat(unknown ? [f.unknown || 0] : [])
        .concat([s.fit_rate ? interval(s.fit_rate.wilson95) : '–']);
    });
    var d = accStratum('links-deps');
    var scopeName = { runtime: 'Runtime', optional: 'Optional', dev: 'Dev (makes no link on the site)' };
    var depRows = d && d.by_scope ? ['runtime', 'optional', 'dev'].filter(function (k) { return d.by_scope[k]; }).map(function (k) {
      var b = d.by_scope[k];
      return [scopeName[k], b.n_checked, b.fit.fits, b.fit.partly, b.fit.no];
    }).concat(d.fit ? [['All', d.n_checked + ' of ' + fmt(d.population),
      d.fit.fits + (d.fit_rate ? ' (' + pct(d.fit_rate.rate) + ', 95% interval ' + interval(d.fit_rate.wilson95) + ')' : ''), d.fit.partly, d.fit.no]] : []) : [];

    return h('section', { class: 'prose acc' },
      h('h2', { id: 'accuracy' }, 'How accurate is this?'),
      h('div', { class: 'acc-callout', role: 'note' },
        h('p', null, h('b', null, conf ? 'Checked by an AI agent; ' + fmt(conf) + ' of ' + fmt(M) + ' verdicts confirmed by a person.'
          : 'Checked by an AI agent, not yet confirmed by a person.')),
        h('p', null, 'An AI agent read the code behind a fixed random sample of ' + fmt(M) + ' claims and links, at the commits the data cites, and judged each one. ' +
          (conf ? fmt(conf) + ' of ' + fmt(M) + ' verdicts have been confirmed by a person; the rest are the agent’s alone.'
            : 'None has been confirmed by a person yet (0 of ' + fmt(M) + '), so treat the numbers as a first measurement.')),
        h('p', { class: 'small' }, (smp.drawn ? 'Sample drawn ' + fmtDay(smp.drawn) + ' from the data read ' + onDays(sampleOn) + (smp.seed != null ? ', seed ' + smp.seed : '') + '. ' : '') +
          (newer && siteOn.length ? 'The data on this site was read ' + onDays(siteOn) + ', so the sample may not describe it exactly. ' : ''),
          'Method: ', ref('/blob/main/docs/accuracy.md', 'how the sample was drawn and judged', 'docs/accuracy.md'),
          '. Verdicts: ', ref('/tree/main/tests/accuracy', 'every item with its reason', 'tests/accuracy/'), '.')),
      h('p', null, h('b', null, 'In short: '), 'links are correct as stated; sharing a container format rarely means two tools fit; direct dependencies and domain formats are the strongest evidence.'),
      h('h3', null, 'Is the data right as stated?'),
      h('p', { class: 'small' }, 'For a claim: the cited line really reads, writes or uses that term. For a link: both tools really do that I/O in their main code (for a direct dependency, the manifest declares it as cited). An unclear item counts as not correct.'),
      accTable('Precision by kind of claim or link', ['What was checked', 'Sampled from', 'Correct', 'Precision', '95% interval', 'Confirmed by a person'], precision),
      h('h3', null, 'Do linked tools fit?'),
      h('p', { class: 'small' }, 'A link can be right as stated and still say little: two tools can both write and read NetCDF with entirely different contents. So each sampled link was also judged on whether the writer’s output would plausibly be meaningful input for the reader.'),
      fitRows.length ? accTable('Fit of format links, by label, strongest first', ['Label', 'Checked', 'Fit', 'Partly', 'Format only', 'No'].concat(unknown ? ['Unknown'] : []).concat(['Fit, 95% interval']), fitRows) : null,
      fitRows.length ? h('ul', { class: 'small' },
        h('li', null, h('b', null, 'Fit'), ': the reader takes such files as general input (an importer or a parser), and the writer’s output has the kind of data and structure it needs.'),
        h('li', null, h('b', null, 'Partly'), ': the same kind of data, but the reader would need adapting; most often it loads such files only as one step of its own pipeline.'),
        h('li', null, h('b', null, 'Format only'), ': the same container, but one end is generic (a file-format library or a save helper), so nothing shows what the files hold.'),
        h('li', null, h('b', null, 'No'), ': the contents don’t line up: different kinds of data, or the reader needs variables or structure the writer never produces.')) : null,
      depRows.length ? accTable('Direct dependencies: does the dependent tool use what it declares?', ['Scope', 'Checked', 'Imported in main code', 'Only in tests or examples', 'Never imported'], depRows) : null,
      h('p', { class: 'small muted' }, 'Samples are small, and the intervals are 95% Wilson intervals, which assume independent items. Links share writers and readers, so the real uncertainty is larger. Fit is a judgement from reading the code at both ends; nothing was run.'));
  }

  function renderAbout() {
    add(main, crumbs([{ label: 'About' }]));
    add(main, h('section', { class: 'prose' },
      h('h1', null, 'About Plug Map'),
      h('p', { class: 'lede' }, 'Tools in climate, energy and environmental science rarely say, in a way you can search, which data they can take in and hand on. Plug Map works it out from the source and shows its evidence, so you can see which tools could be chained together and where the gaps are.'),
      h('h2', null, 'How a category is mapped'),
      h('ul', null,
        h('li', null, 'The project list comes from the OpenSustain.tech catalog, one category at a time.'),
        h('li', null, 'Each repository is shallow-cloned: only top-level docs and manifests, plus source code in Python, Julia, R, C, C++, Fortran, Java, MATLAB, Modelica, Rust, JavaScript and TypeScript. Nothing is executed.'),
        h('li', null, 'Three readers record claims. ', h('b', null, 'Code calls'), ' such as to_netcdf or read_parquet give a direction (reads, writes, speaks, pulls) with file and line. ',
          h('b', null, 'Dependency files'), ' show that a tool uses a library tied to a format or ecosystem. ', h('b', null, 'README text'), ' catches standards and data sources the other two miss.'),
        h('li', null, 'Code in tests, examples, docs, notebooks and benchmarks is read too, but a call found only there is marked and does not count as a direction. A test that writes a NetCDF fixture doesn’t mean the tool exports NetCDF.'),
        h('li', null, 'What counts as a format, protocol or data source lives in the vocabulary files, not in code. Adding a term is a pull request.'),
        h('li', null, 'An optional AI step reads READMEs of tools the rules found little in and proposes new terms. Proposals are only kept if their supporting quote is really in the README, and a person decides.')),
      h('h2', null, 'Reading the numbers'),
      h('ul', null,
        h('li', null, h('b', null, 'Plug'), ': a specific format, protocol, standard, data source or ecosystem. General formats (CSV, JSON, YAML, Excel and similar) are shown on tool pages but not counted.'),
        h('li', null, h('b', null, 'Upstream / downstream'), ': tools this one builds on (it declares their package as a dependency) or that build on it, and tools that write a format this one reads, or read a format it writes, from calls in their own code (not tests or examples). A shared format shows the tools could fit together, not that they do, so each link is labelled by how much the evidence shows, strongest first:',
          h('ul', null, D.tiers.map(function (id) {
            return h('li', null, h('b', null, tierInfo(id).name), ': ' + aboutTier(id));
          })),
          'Within each label, matches on rarer formats rank higher.'),
        h('li', null, h('b', null, 'Data snapshot'), ': the day a category’s repositories were read. Each claim links to the commit read that day, so it stays checkable after the tool changes. Categories are re-mapped from time to time, so the date can differ between categories. When the extraction rules improve, claims can be extracted again from the same commits: the snapshot date stays and the extraction date moves.'),
        h('li', null, h('b', null, tierInfo('names').name), ': for NetCDF, Zarr and HDF5, Plug Map also records the CF standard names, ERA5 variable names and CF conventions in the code of the file that reads or writes. ' + namesFinding() + ' Names elsewhere in a tool’s code are not seen.'),
        h('li', null, 'Claims are machine-made. Each claim shows its evidence so you can judge.' + (D.acc ? ' How often they are right, in a checked sample, is below.' : ''))),
      h('h2', null, 'Licence and citation'),
      h('p', null, 'The data is published under ', h('a', { href: 'https://creativecommons.org/licenses/by/4.0/' }, 'CC BY 4.0'),
        ' and the code under the MIT licence. Star counts and last-commit dates come from ', h('a', { href: 'https://ecosyste.ms' }, 'ecosyste.ms'),
        ' (CC BY-SA 4.0); evidence quotes come from each tool’s own repository. To cite Plug Map, use its CITATION.cff and give the data snapshot date: when the repositories were read.'),
      h('p', { class: 'small' }, 'Plug Map by AbdulSalam416, CC BY 4.0. Data snapshot ' + snapshotText(D.raw.snapshot) +
        (D.raw.extracted ? '; claims extracted ' + snapshotText(D.raw.extracted) : '') + '.')));
    add(main, accuracySection());
    add(main, h('section', { class: 'stack', style: 'gap:48px' },
      h('h2', { class: 'section-title', id: 'data' }, 'The data so far'), dataSections()));
  }

  // ---------- shell: theme toggle and mobile menu ----------
  var themeBtn = document.getElementById('themeToggle');
  function themeLabel() {
    var dark = document.documentElement.getAttribute('data-theme') === 'dark';
    themeBtn.setAttribute('aria-label', 'Switch to ' + (dark ? 'light' : 'dark') + ' theme');
  }
  themeBtn.addEventListener('click', function () {
    var next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    try { localStorage.setItem('theme', next); } catch (e) { /* applies for this visit only */ }
    themeLabel();
  });
  themeLabel();

  var navBtn = document.getElementById('navToggle'), mobileNav = document.getElementById('mobile-nav');
  function setMenu(open) {
    navBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
    navBtn.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
    mobileNav.hidden = !open;
  }
  navBtn.addEventListener('click', function () { setMenu(mobileNav.hidden); });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && !mobileNav.hidden) { setMenu(false); navBtn.focus(); } });
  window.addEventListener('hashchange', function () { setMenu(false); });

  // ---------- load ----------
  function fail(msg) {
    main.textContent = '';
    main.removeAttribute('aria-busy');
    add(main, h('section', { class: 'panel' }, h('h2', null, 'Could not load the data'),
      h('p', { class: 'error' }, msg),
      h('button', { type: 'button', class: 'btn', onclick: function () { location.reload(); } }, 'Try again'),
      h('p', { class: 'small' }, 'If you opened this file directly, serve it instead: run ', h('code', { class: 'mono' }, 'python -m plugmap serve'),
        ' and open http://localhost:8080. If the data is missing, run ', h('code', { class: 'mono' }, 'python -m plugmap site'), '.')));
  }
  function getJSON(url) {
    return fetch(url).then(function (r) { if (!r.ok) { throw new Error(url + ': HTTP ' + r.status); } return r.json(); });
  }
  getJSON('data/index.json').then(function (index) {
    var built = document.getElementById('built');
    if (index.snapshot) {
      built.textContent = ' · data snapshot ' + snapshotText(index.snapshot) +
        (extractedText(index) ? ' · extracted ' + extractedText(index) : '');
    }
    var mapped = index.cats.filter(function (c) { return c.s === 'mapped'; });
    return Promise.all(mapped.map(function (c) { return getJSON('data/' + c.slug + '.json'); })
      .concat([getJSON('data/links.json'), getJSON('data/converters.json'),
        // The accuracy sample, for the About page only: the site works without it.
        index.accuracy ? getJSON('data/accuracy.json').catch(function () { return null; }) : null])).then(function (files) {
      D = prep(index, files.slice(0, -3), files[files.length - 3], files[files.length - 2]);
      D.acc = files[files.length - 1];
      main.removeAttribute('aria-busy');
      route();
    });
  }).catch(function (e) { fail(e.message); });
  window.addEventListener('hashchange', route);
})();
