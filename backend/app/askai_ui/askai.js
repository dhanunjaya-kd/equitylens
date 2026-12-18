/* Ask AI — the ✦ assistant on every EquityLens page (Dec 2026).
   A small standalone script (no build step): index.html loads it after the app. It talks to
   POST /api/ai/stream/ask (backend/app/askai.py), which reads EquityLens's own data first and then asks the AI
   chosen in Settings → AI. Open it from anywhere: window.EQLAskAI.open('question') or
   window.dispatchEvent(new CustomEvent('eql-ask', {detail: {question}})). */
(function () {
  'use strict'
  if (window.EQLAskAI) return
  var KEY = 'eql_askai_v1'
  // EquityLens-native tabs first (its own features), then the market-time tabs.
  var SUGG = {
    IN: [
      ['Research', ["Show me today's Top Picks", 'Best quality stocks by business score', 'Which stocks look undervalued by valuation score?',
        'TCS vs INFY — which is better?', 'Top Picks in Banks', 'How does EquityLens score a stock?']],
      ['Smart money & events', ['Bulk and block deals today', 'Insider buying this month', 'Stocks under surveillance (ASM / GSM)',
        'Results calendar this week', 'Economic events this week', 'Chart patterns found today']],
      ['Funds & IPO', ['Best flexi cap mutual fund', 'Explain Parag Parikh Flexi Cap fund', 'Which IPOs are open or coming up?',
        'Index fund vs active fund for a long SIP', 'How do I compare two funds in EquityLens?']],
      ['Intraday', ['Why is the Indian market moving today?', 'Top gainers and losers today and why', 'NIFTY technical view today',
        'Biggest news moving stocks today', 'FII / DII activity today', "What is on today's Pre-Market brief?"]],
      ['Weekly', ['What happened in the market this week and why?', 'Which sectors were strongest and weakest this week?',
        'FII and DII flows this week — buying or selling?', 'What events are coming next week (RBI, Fed, results)?',
        'How is my watchlist doing this week?']],
      ['Monthly', ['What happened to NIFTY this month and why?', 'NIFTY monthly returns this year with reasons',
        'Which sectors led last month and why?', 'FII flows last month — what changed?', 'How is my portfolio doing?']],
      ['Stocks & history', ['How much did TCS return in 2024 and why?', 'Why did RELIANCE fall last year?',
        'BANKNIFTY yearly returns, last 5 years', 'HDFCBANK biggest drawdown in the last 3 years and why',
        'Is INFY cheap or expensive vs its history?']],
      ['Learn', ['Explain P/E vs PEG simply', 'What is a good ROCE?', 'What do Piotroski and Altman scores mean?',
        'How do FII flows affect NIFTY?', 'How do I use the EquityLens screener?', 'What does the entry decision on a stock page mean?',
        'How is fair value worked out in the Valuation Lab?']],
    ],
    US: [
      ['Research', ["Show me today's US Top Picks", 'Best quality US stocks by business score', 'Which US stocks look undervalued by valuation score?',
        'AAPL vs MSFT — which is better?', 'Top Picks in Information Technology', 'How does EquityLens score a stock?']],
      ['Smart money & events', ['US insider buying this month', 'Earnings calendar this week', 'Economic events this week (Fed, CPI)',
        'Chart patterns found today', 'Which US sectors are strongest today?']],
      ['Funds & IPO', ['Explain the SPY ETF', 'Which US IPOs are open or coming up?', 'Index ETF vs active fund for the long term']],
      ['Intraday', ['Why is the US market moving today?', 'Top US gainers and losers today and why', 'S&P 500 technical view today',
        'Biggest US market news today', "What is on today's US Pre-Market brief?"]],
      ['Weekly', ['What happened in the US market this week and why?', 'Which US sectors were strongest this week?',
        'What events are coming next week (Fed, CPI, earnings)?', 'How is my watchlist doing this week?']],
      ['Monthly', ['What happened to the S&P 500 this month and why?', 'Nasdaq monthly returns this year with reasons',
        'Which US sectors led last month and why?', 'How is my portfolio doing?']],
      ['Stocks & history', ['How much did NVDA return in 2024 and why?', 'Why did TSLA fall in 2022?',
        'S&P 500 yearly returns, last 5 years', 'AAPL biggest drawdown in the last 3 years and why',
        'Is MSFT cheap or expensive vs its history?']],
      ['Learn', ['Explain P/E vs PEG simply', 'What is a good ROIC?', 'How do Fed rate moves affect stocks?',
        'What is an ETF expense ratio?', 'How do I use the EquityLens screener?']],
    ],
  }
  var STOCK_Q = ['What does the EquityLens verdict on {S} mean?', '{S} scorecard explained: growth, quality, strength, cash',
    'Is {S} cheap or expensive vs fair value?', 'Explain {S} forensic scores simply (Piotroski, Altman, Beneish)',
    'What does the entry decision for {S} say?', '{S} price map levels', '{S} smart money: deals and insiders',
    '{S} 3, 5 and 10 year outlook', 'How has {S} performed this year and why?', '{S} biggest drawdown in the last 3 years and why',
    'What are the biggest risks for {S}?', '{S} yearly returns, last 5 years']
  // the Stock page's own AI tools (✨ AI tab): one tap opens them
  var STOCK_TOOLS = [['🧠 Research note', 'ai'], ['⚔️ Bull vs Bear', 'ai'], ['🎯 Guidance check', 'ai'], ['📍 Price map', 'pricemap'], ['🔬 Forensics', 'forensics'], ['🧮 Valuation Lab', 'valuation']]
  function goTo(route) { location.hash = '#/' + route; if (window.innerWidth < 1100) close() }

  // ---------------------------------------------------------------- helpers
  function h(tag, attrs) {
    var el = document.createElement(tag)
    if (attrs) for (var k in attrs) {
      var v = attrs[k]
      if (v == null || v === false) continue
      if (k === 'class') el.className = v
      else if (k === 'text') el.textContent = v
      else if (k.slice(0, 2) === 'on') el.addEventListener(k.slice(2), v)
      else el.setAttribute(k, v === true ? '' : v)
    }
    for (var i = 2; i < arguments.length; i++) add(el, arguments[i])
    return el
  }
  function add(el, c) {
    if (c == null || c === false) return
    if (Array.isArray(c)) { c.forEach(function (x) { add(el, x) }); return }
    el.appendChild(typeof c === 'object' ? c : document.createTextNode(String(c)))
  }
  var NS = 'http://www.w3.org/2000/svg'
  function s(tag, attrs) {
    var el = document.createElementNS(NS, tag)
    for (var k in attrs || {}) if (attrs[k] != null) el.setAttribute(k, attrs[k])
    for (var i = 2; i < arguments.length; i++) { var c = arguments[i]; if (c != null) el.appendChild(typeof c === 'object' ? c : document.createTextNode(String(c))) }
    return el
  }
  function ls(k, d) { try { return localStorage.getItem(k) || d } catch (e) { return d } }
  function market() { return ls('eql_market', 'IN') === 'US' ? 'US' : 'IN' }
  var STOCK_TABS = ['chart', 'financials', 'forensics', 'valuation', 'pricemap', 'ai']
  function route() {
    var parts = decodeURIComponent((location.hash || '').replace(/^#\/?/, '')).split('?')[0].split('/').filter(Boolean)
    var tab = parts[0] === 'stock' && STOCK_TABS.indexOf(parts[2]) >= 0 ? parts[2] : ''
    return { page: parts[0] || 'home', symbol: parts[0] === 'stock' && parts[1] ? parts[1].toUpperCase() : '', tab: tab }
  }
  // Allowlisted context only: page (stock tab when on one), symbol, market. Never holdings/watchlist contents.
  function pageContext() {
    var r = route()
    return { page: r.tab || r.page, symbol: r.symbol, market: market() }
  }
  function watchSymbols() {
    try {
      var raw = JSON.parse(localStorage.getItem('eql_watch') || '[]'), out = []
      var lists = Array.isArray(raw) ? [{ items: raw }] : (raw && raw.lists) || []
      lists.forEach(function (l) { (l.items || []).forEach(function (i) { if (i && i.symbol && out.indexOf(i.symbol) < 0) out.push(i.symbol) }) })
      return out.slice(0, 30)
    } catch (e) { return [] }
  }
  function tick(sym) { return String(sym || '').replace(/^US:/, '') }

  // safe rich text: paragraphs, '## ' headings, '- ' / '1. ' bullets, **bold**, `code`. Text nodes only, never HTML.
  function inline(text) {
    var out = [], re = /(\*\*[^*]+\*\*|`[^`]+`)/g, last = 0, m
    while ((m = re.exec(text))) {
      if (m.index > last) out.push(text.slice(last, m.index))
      var t = m[0]
      out.push(t[0] === '`' ? h('code', { text: t.slice(1, -1) }) : h('strong', { text: t.slice(2, -2) }))
      last = m.index + t.length
    }
    if (last < text.length) out.push(text.slice(last))
    return out
  }
  function rich(text) {
    var box = h('div'), list = null
    String(text || '').split('\n').forEach(function (raw) {
      var line = raw.trim(), b = line.match(/^(?:[-*•]|\d+[.)])\s+(.*)$/)
      if (b) { if (!list) { list = h('ul'); box.appendChild(list) } list.appendChild(h('li', null, inline(b[1]))); return }
      list = null
      if (!line) return
      var hd = line.match(/^#{1,4}\s+(.*)$/)
      box.appendChild(hd ? h('div', { class: 'ak-h' }, inline(hd[1].replace(/\*\*/g, ''))) : h('p', null, inline(line)))
    })
    return box
  }
  function fmt(v, unit) {
    if (v == null || isNaN(v)) return '—'
    var n = Number(v).toLocaleString(market() === 'US' ? 'en-US' : 'en-IN', { maximumFractionDigits: Math.abs(v) < 100 ? 2 : 0 })
    return (unit === '₹' || unit === '$' ? unit : '') + n + (unit === '%' ? '%' : '')
  }

  // ---------------------------------------------------------------- charts (data from EquityLens, never from AI text)
  function lineChart(c) {
    var pts = c.points || []; if (pts.length < 2) return null
    var W = 480, H = 190, L = 50, R = 10, T = 14, B = 26
    var ys = pts.map(function (p) { return p[1] }), lo = Math.min.apply(null, ys), hi = Math.max.apply(null, ys), sp = hi - lo || 1
    var x = function (i) { return L + i / (pts.length - 1) * (W - L - R) }, y = function (v) { return T + (1 - (v - lo) / sp) * (H - T - B) }
    var d = pts.map(function (p, i) { return (i ? 'L' : 'M') + x(i).toFixed(1) + ',' + y(p[1]).toFixed(1) }).join('')
    var tone = ys[ys.length - 1] >= ys[0] ? 'ak-up' : 'ak-down'
    var g = s('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img', 'aria-label': c.title })
    ;[0, 0.5, 1].forEach(function (f) {
      var yy = T + f * (H - T - B)
      g.appendChild(s('line', { x1: L, x2: W - R, y1: yy, y2: yy, class: 'ak-grid' }))
      g.appendChild(s('text', { x: L - 6, y: yy + 4, 'text-anchor': 'end', class: 'ak-axis' }, fmt(hi - f * sp, c.unit)))
    })
    g.appendChild(s('path', { d: d + 'L' + x(pts.length - 1) + ',' + (H - B) + 'L' + L + ',' + (H - B) + 'Z', class: 'ak-area ' + tone }))
    g.appendChild(s('path', { d: d, pathLength: 1, class: 'ak-line ' + tone }))
    ;(c.markers || []).forEach(function (m) {
      var i = pts.findIndex(function (p) { return p[0] >= m.x }); if (i < 0) return
      var cx = x(i), cy = y(pts[i][1])
      g.appendChild(s('g', { class: 'ak-mk ak-' + m.tone }, s('circle', { cx: cx, cy: cy, r: 4 }),
        s('text', { x: Math.min(Math.max(cx, L + 30), W - 44), y: m.tone === 'down' ? cy + 16 : cy - 8, 'text-anchor': 'middle' }, m.label),
        s('title', null, m.label + ' · ' + pts[i][0] + ' · ' + fmt(pts[i][1], c.unit))))
    })
    g.appendChild(s('text', { x: L, y: H - 8, class: 'ak-axis' }, pts[0][0]))
    g.appendChild(s('text', { x: W - R, y: H - 8, 'text-anchor': 'end', class: 'ak-axis' }, pts[pts.length - 1][0]))
    return g
  }
  function barChart(c) {
    var bars = c.bars || []; if (bars.length < 2) return null
    var W = 480, H = 170, L = 42, R = 8, T = 12, B = 24
    var vals = bars.map(function (b) { return b[1] }), hi = Math.max(0, Math.max.apply(null, vals)), lo = Math.min(0, Math.min.apply(null, vals)), sp = hi - lo || 1
    var y = function (v) { return T + (1 - (v - lo) / sp) * (H - T - B) }, bw = (W - L - R) / bars.length, step = Math.ceil(bars.length / 8)
    var g = s('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img', 'aria-label': c.title })
    g.appendChild(s('line', { x1: L, x2: W - R, y1: y(0), y2: y(0), class: 'ak-zero' }))
    g.appendChild(s('text', { x: L - 6, y: T + 4, 'text-anchor': 'end', class: 'ak-axis' }, fmt(hi, c.unit)))
    g.appendChild(s('text', { x: L - 6, y: H - B, 'text-anchor': 'end', class: 'ak-axis' }, fmt(lo, c.unit)))
    bars.forEach(function (b, i) {
      var r = s('rect', { x: L + i * bw + bw * 0.12, width: bw * 0.76, y: Math.min(y(b[1]), y(0)), height: Math.max(1, Math.abs(y(b[1]) - y(0))),
        class: 'ak-barr ' + (b[1] >= 0 ? 'ak-up' : 'ak-down'), style: 'animation-delay:' + Math.min(i * 25, 900) + 'ms;transform-origin:0 ' + y(0) + 'px' },
        s('title', null, b[0] + ': ' + fmt(b[1], c.unit)))
      g.appendChild(r)
      if (i % step === 0) g.appendChild(s('text', { x: L + i * bw + bw / 2, y: H - 8, 'text-anchor': 'middle', class: 'ak-axis' },
        String(b[0]).replace(/^20(\d\d)-(\d\d)$/, '$2/$1')))
    })
    return g
  }
  function chartsEl(list) {
    if (!list || !list.length) return null
    return h('div', { class: 'ak-charts' }, list.map(function (c) {
      var g = c.type === 'line' ? lineChart(c) : barChart(c)
      return g && h('figure', { class: 'ak-fig' }, h('figcaption', { text: c.title }), g, c.note ? h('div', { class: 'ak-note', text: c.note }) : null)
    }))
  }

  // ---------------------------------------------------------------- state
  var st = { open: false, busy: false, msgs: [], pct: 0, step: '', stream: '', tab: 0, lang: ls('eql_askai_lang', 'en'), settings: null, err: '', deep: ls('eql_askai_deep', '0') === '1', contextCleared: false }
  try { var saved = JSON.parse(sessionStorage.getItem(KEY) || 'null'); if (saved && Array.isArray(saved.msgs)) st.msgs = saved.msgs.slice(-30) } catch (e) { /* ignore */ }
  function persist() { try { sessionStorage.setItem(KEY, JSON.stringify({ msgs: st.msgs.slice(-30) })) } catch (e) { /* ignore */ } }

  var root = h('div', { id: 'eql-askai' })
  var launch = h('button', { class: 'ak-launch', type: 'button', 'aria-label': 'Open Ask AI', title: 'Ask AI — markets, stocks, EquityLens', onclick: function () { open() } },
    h('span', { class: 'ak-spark', 'aria-hidden': 'true', text: '✦' }), h('span', { text: 'Ask AI' }))
  var dot = h('span', { class: 'ak-dot', 'aria-hidden': 'true' })
  var modelTag = h('span', { class: 'ak-model', text: 'AI' })
  var body = h('div', { class: 'ak-body', 'aria-live': 'polite' })
  var ta = h('textarea', { rows: 2, maxlength: 2000, 'aria-label': 'Ask EquityLens AI', placeholder: 'Ask about markets, a stock or index, your portfolio, or EquityLens…' })
  var sendBtn = h('button', { class: 'ak-send', type: 'submit', 'aria-label': 'Send question' }, '→ ', h('span', { text: 'Ask' }))
  var langSel = h('select', { 'aria-label': 'Answer language', onchange: function () { st.lang = langSel.value; try { localStorage.setItem('eql_askai_lang', st.lang) } catch (e) { /* ignore */ } } },
    h('option', { value: 'en', text: 'English' }), h('option', { value: 'te-en', text: 'Telugu + English' }))
  langSel.value = st.lang
  var modelLine = h('span', { class: 'ak-mk2' })
  var ctxChip = h('span', { class: 'ak-ctxchip' })
  var explainStockBtn = h('button', { type: 'button', title: 'Explain this stock from EquityLens data', text: 'Explain this stock',
    onclick: function () { var r = route(); if (r.symbol) ask('Explain ' + tick(r.symbol) + ': verdict, scores, fair value, entry decision and biggest risks') } })
  var deepToggle = h('input', { type: 'checkbox', 'aria-label': 'Deep mode: second AI opinion, extra credits',
    onchange: function () { st.deep = deepToggle.checked; try { localStorage.setItem('eql_askai_deep', st.deep ? '1' : '0') } catch (e) { /* ignore */ } } })
  deepToggle.checked = st.deep
  function renderContext() {
    var c = pageContext()
    ctxChip.textContent = ''
    if (st.contextCleared) {
      ctxChip.appendChild(h('span', { text: 'Context off' }))
      ctxChip.appendChild(h('button', { type: 'button', class: 'ak-ctx-x', title: 'Use page context again', text: '↺',
        onclick: function () { st.contextCleared = false; renderContext() } }))
    } else {
      ctxChip.appendChild(h('span', { text: (c.market === 'US' ? '🇺🇸' : '🇮🇳') + ' ' + c.page + (c.symbol ? ' · ' + tick(c.symbol) : '') }))
      ctxChip.appendChild(h('button', { type: 'button', class: 'ak-ctx-x', 'aria-label': 'Clear page context', title: 'Clear context: send no page/stock with questions', text: '×',
        onclick: function () { st.contextCleared = true; renderContext() } }))
    }
    explainStockBtn.style.display = route().symbol && !st.contextCleared ? '' : 'none'
  }
  var panel = h('section', { class: 'ak-panel', role: 'dialog', 'aria-label': 'Ask AI' },
    h('header', { class: 'ak-head' },
      h('div', { class: 'ak-title' }, h('span', { class: 'ak-spark', 'aria-hidden': 'true', text: '✦' }), 'Ask AI', modelTag),
      h('button', { class: 'ak-hbtn', type: 'button', onclick: newChat, text: 'New chat' }),
      h('button', { class: 'ak-x', type: 'button', 'aria-label': 'Close Ask AI', onclick: close, text: '×' })),
    body,
    h('form', { class: 'ak-foot', onsubmit: function (e) { e.preventDefault(); ask() } },
      h('div', { class: 'ak-tool' }, ctxChip,
        h('button', { type: 'button', title: 'Explain this screen (free, from the knowledge base)', text: 'Explain this screen',
          onclick: function () { ask('Explain this screen', { explain: 'screen' }) } }),
        explainStockBtn,
        h('button', { type: 'button', title: 'Ask about the page you are on', onclick: pageQuestion, text: 'This page' }), langSel),
      h('div', { class: 'ak-tool' },
        h('label', { class: 'ak-deep', title: 'Off by default. When on, a second configured AI provider critiques the answer — this costs extra credits.' },
          deepToggle, 'Deep · 2nd opinion (extra credits)'), modelLine),
      h('div', { class: 'ak-in' }, ta, sendBtn),
      h('p', { class: 'ak-fine', text: 'Research support, not advice. Figures not in EquityLens data are flagged — check them.' })))
  root.appendChild(launch); root.appendChild(panel)

  ta.addEventListener('keydown', function (e) { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); ask() } })
  ta.addEventListener('input', function () { ta.style.height = 'auto'; ta.style.height = Math.min(130, ta.scrollHeight) + 'px'; sendBtn.disabled = st.busy || !ta.value.trim() })
  panel.addEventListener('keydown', function (e) { if (e.key === 'Escape') { e.stopPropagation(); close() } })

  function loadSettings() {
    fetch('/api/ai/settings', { credentials: 'same-origin' }).then(function (r) { return r.ok ? r.json() : null }).then(function (x) {
      st.settings = x
      if (!x) { modelTag.textContent = 'Sign in'; modelTag.className = 'ak-model ak-bad'; return }
      var lab = { claude: 'Claude', openai: 'ChatGPT', gemini: 'Gemini', nvidia: 'NVIDIA', groq: 'Groq', grok: 'Grok', ollama: 'Ollama', demo: 'Demo' }[x.provider] || x.provider
      modelTag.textContent = x.ready ? lab : lab + ' · no key'
      modelTag.className = 'ak-model' + (x.ready ? '' : ' ak-bad')
      var m = { claude: x.claude_model, openai: x.openai_model, gemini: x.gemini_model, nvidia: x.nvidia_model, groq: x.groq_model, grok: x.grok_model, ollama: x.ollama_model }[x.provider]
      var names = { claude: 'Claude', openai: 'ChatGPT', gemini: 'Gemini', nvidia: 'NVIDIA', groq: 'Groq', grok: 'Grok', ollama: 'Ollama' }
      var fb = (x.fallback_chain || []).map(function (p) { return names[p] || p })
      var web = x.providers_ready && (x.providers_ready.claude || x.providers_ready.gemini || x.providers_ready.openai)
      modelLine.textContent = (m ? lab + ' · ' + m : lab) + (fb.length ? ' · fallback: ' + fb.join(' → ') : '') + (web ? ' · web search on' : ' · no web search')
    }).catch(function () { /* offline */ })
  }


  // ---------------------------------------------------------------- visual dashboard cards (Step 2)
  // Backend-built from EquityLens data only (never AI text), English, zero credits. Text nodes only.
  function pctTxt(v) { return v == null || isNaN(v) ? '—' : (v > 0 ? '+' : '') + Number(v).toFixed(1) + '%' }
  function scoreRow(sc) {
    var v = Math.max(0, Math.min(100, Number(sc.value) || 0))
    return h('div', { class: 'ak-score' }, h('span', { class: 'ak-score-l', text: sc.label }),
      h('span', { class: 'ak-score-track' }, h('i', { class: v >= 70 ? 'ak-g' : v >= 45 ? 'ak-y' : 'ak-r', style: 'width:' + v + '%' })),
      h('b', { text: String(Math.round(v)) }))
  }
  function cardHead(c, title) {
    return h('div', { class: 'ak-card-h' }, h('b', { text: title || c.title || '' }),
      c.label ? h('span', { class: 'ak-card-tag', text: c.label }) : null)
  }
  function fvLadder(fv) {
    if (!fv || fv.low == null || fv.high == null || fv.mid == null) return null
    var vals = [fv.low, fv.mid, fv.high].concat(fv.price != null ? [fv.price] : [])
    var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals), sp = (hi - lo) || 1
    lo -= sp * 0.06; hi += sp * 0.06; sp = hi - lo
    var pos = function (v) { return ((v - lo) / sp * 100).toFixed(1) + '%' }
    var track = h('div', { class: 'ak-ladder' },
      h('i', { class: 'ak-ladder-range', style: 'left:' + pos(fv.low) + ';width:' + ((fv.high - fv.low) / sp * 100).toFixed(1) + '%' }),
      h('i', { class: 'ak-ladder-mid', style: 'left:' + pos(fv.mid), title: 'Fair value mid ' + fmt(fv.mid) }))
    if (fv.price != null) track.appendChild(h('i', { class: 'ak-ladder-price', style: 'left:' + pos(fv.price), title: 'Price ' + fmt(fv.price) }))
    return h('div', { class: 'ak-fv' },
      h('div', { class: 'ak-fv-h' }, h('span', { text: 'Fair value ' + fmt(fv.low) + ' – ' + fmt(fv.high) + ' (mid ' + fmt(fv.mid) + ')' }),
        fv.upside != null ? h('b', { class: fv.upside >= 0 ? 'ak-pos' : 'ak-neg', text: 'upside ' + pctTxt(fv.upside) }) : null),
      track,
      h('div', { class: 'ak-ladder-lab' }, h('span', { text: 'Low' }), h('span', { text: 'Mid' }),
        fv.price != null ? h('span', { class: 'ak-ladder-p', text: 'Price ' + fmt(fv.price) }) : null, h('span', { text: 'High' })))
  }
  function stockCard(c) {
    var box = h('div', { class: 'ak-card' }, cardHead(c, (c.title || '') + (c.symbol ? ' · ' + c.symbol : '')))
    if (c.verdict) box.appendChild(h('div', { class: 'ak-verdict', text: c.verdict }))
    if (c.verdict_summary) box.appendChild(h('p', { class: 'ak-card-sub', text: c.verdict_summary }))
    ;(c.scores || []).forEach(function (sc) { box.appendChild(scoreRow(sc)) })
    var lad = fvLadder(c.fair_value); if (lad) box.appendChild(lad)
    var chips = h('div', { class: 'ak-chips' })
    if (c.entry) chips.appendChild(h('span', { class: 'ak-chip ak-m', text: 'Entry: ' + c.entry }))
    ;(c.horizons || []).forEach(function (hz) { chips.appendChild(h('span', { class: 'ak-chip', text: hz.years + 'y: ' + hz.stance })) })
    ;(c.forensics || []).forEach(function (f) { chips.appendChild(h('span', { class: 'ak-chip', text: f.label + ' ' + f.display })) })
    if (c.red_flags != null) chips.appendChild(h('span', { class: 'ak-chip' + (c.red_flags ? ' ak-chip-bad' : ''), text: 'Red flags: ' + c.red_flags }))
    if (chips.childNodes.length) box.appendChild(chips)
    return box
  }
  function historyCard(c) {
    var stat = function (lab, val, cls) { return h('div', { class: 'ak-stat' }, h('span', { text: lab }), h('b', { class: cls || '', text: val })) }
    var box = h('div', { class: 'ak-card' }, cardHead(c))
    box.appendChild(h('div', { class: 'ak-stats' },
      stat('Return', pctTxt(c.return_pct), c.return_pct >= 0 ? 'ak-pos' : 'ak-neg'),
      stat('Max drawdown', pctTxt(c.max_drawdown_pct), 'ak-neg'),
      stat('High', fmt(c.high, c.unit) + (c.high_date ? ' · ' + c.high_date : '')),
      stat('Low', fmt(c.low, c.unit) + (c.low_date ? ' · ' + c.low_date : '')),
      c.best_month ? stat('Best month', c.best_month.month + ' ' + pctTxt(c.best_month.return_pct), 'ak-pos') : null,
      c.worst_month ? stat('Worst month', c.worst_month.month + ' ' + pctTxt(c.worst_month.return_pct), 'ak-neg') : null))
    if (c.drawdown_peak_date) box.appendChild(h('p', { class: 'ak-card-sub', text: 'Drawdown ' + c.drawdown_peak_date + ' → ' + c.drawdown_trough_date +
      (c.drawdown_recovered_on ? ', recovered ' + c.drawdown_recovered_on : ', not yet recovered in this period') + '.' }))
    return box
  }
  function compareCard(c) {
    var box = h('div', { class: 'ak-card' }, cardHead(c))
    box.appendChild(h('div', { class: 'ak-compare' }, (c.stocks || []).map(function (s) {
      var col = h('div', { class: 'ak-compare-col' }, h('b', { text: s.symbol }), s.company ? h('div', { class: 'ak-card-sub', text: s.company }) : null,
        s.verdict ? h('div', { class: 'ak-verdict sm', text: s.verdict }) : null)
      ;(s.scores || []).forEach(function (sc) { col.appendChild(scoreRow(sc)) })
      if (s.fair_mid != null) col.appendChild(h('div', { class: 'ak-card-sub', text: 'Fair value mid ' + fmt(s.fair_mid) +
        (s.price != null ? ' · price ' + fmt(s.price) : '') + (s.upside != null ? ' · upside ' + pctTxt(s.upside) : '') }))
      return col
    })))
    return box
  }
  function picksCard(c) {
    var box = h('div', { class: 'ak-card' }, cardHead(c))
    ;(c.rows || []).forEach(function (r, i) {
      box.appendChild(h('div', { class: 'ak-pick' }, h('span', { class: 'ak-pick-n', text: String(i + 1) }),
        h('span', { class: 'ak-pick-s' }, h('b', { text: r.symbol }), r.name ? h('small', { text: r.name }) : null),
        h('span', { class: 'ak-score-track grow' }, h('i', { class: r.overall >= 70 ? 'ak-g' : r.overall >= 45 ? 'ak-y' : 'ak-r', style: 'width:' + Math.max(0, Math.min(100, r.overall || 0)) + '%' })),
        h('b', { text: String(Math.round(r.overall || 0)) }),
        h('span', { class: 'ak-pick-meta', text: 'B ' + Math.round(r.business || 0) + ' · V ' + Math.round(r.valuation || 0) +
          (r.upside != null ? ' · ' + pctTxt(r.upside) : '') })))
    })
    box.appendChild(h('p', { class: 'ak-card-sub', text: 'Overall score bar · B = business, V = valuation, % = upside to fair value. A research shortlist, not a buy list.' }))
    return box
  }
  function knowledgeCard(c) {
    var box = h('div', { class: 'ak-card ak-kb' }, cardHead(c))
    box.appendChild(h('p', { text: c.simple || '' }))
    if (c.example) box.appendChild(h('p', { class: 'ak-kb-ex' }, h('b', { text: 'Example: ' }), c.example))
    if (c.watch_outs && c.watch_outs.length) box.appendChild(h('div', null, h('b', { class: 'ak-kb-w', text: 'Watch out' }),
      h('ul', null, c.watch_outs.map(function (w) { return h('li', { text: w }) }))))
    if (c.route) box.appendChild(h('button', { type: 'button', class: 'ak-link', text: (c.route_label || 'Open') + ' →',
      onclick: function () { goTo(c.route) } }))
    return box
  }
  function cardsEl(list) {
    if (!list || !list.length) return null
    return h('div', { class: 'ak-cards' }, list.map(function (c) {
      try {
        return c.type === 'stock' ? stockCard(c) : c.type === 'history' ? historyCard(c) :
          c.type === 'compare' ? compareCard(c) : c.type === 'picks' ? picksCard(c) :
          c.type === 'knowledge' ? knowledgeCard(c) : null
      } catch (e) { return null }
    }))
  }

  // ---------------------------------------------------------------- render
  function answerEl(m) {
    var r = m.result || {}
    var hasKb = (r.cards || []).some(function (c) { return c.type === 'knowledge' })
    var bub = h('div', { class: 'ak-bub' })
    add(bub, cardsEl(r.cards))
    if (!hasKb) bub.appendChild(rich(m.content))
    add(bub, chartsEl(r.charts))
    if (r.sources && r.sources.length) bub.appendChild(h('div', { class: 'ak-src' }, h('b', { text: 'Sources (web)' }),
      h('ol', null, r.sources.map(function (x) { return /^https:\/\//.test(x.url) ? h('li', null, h('a', { href: x.url, target: '_blank', rel: 'noopener noreferrer', text: x.title || x.url })) : null }))))
    if (r.unverified && r.unverified.length) bub.appendChild(h('div', { class: 'ak-warn', text: (r.web ? 'Not in EquityLens data (from news / AI) — check the sources: ' : 'Check these figures — not in EquityLens data: ') + r.unverified.join(', ') }))
    if (!hasKb && r.links && r.links.length) bub.appendChild(h('div', { class: 'ak-links' }, h('span', { class: 'ak-lk-h', text: 'Open in EquityLens' }),
      r.links.map(function (l) { return h('button', { type: 'button', class: 'ak-link', text: l.label + ' →', onclick: function () { goTo(l.route) } }) })))
    var chips = h('div', { class: 'ak-chips' })
    if (r.answered_by || r.model) chips.appendChild(h('span', { class: 'ak-chip ak-m', text: '✦ Answered by ' + (r.answered_by || r.model) }))
    if (r.deep && r.deep.available) chips.appendChild(h('span', { class: 'ak-chip', text: 'Deep check: ' + r.deep.label }))
    ;(r.evidence || []).forEach(function (e) { chips.appendChild(h('span', { class: 'ak-chip', title: e.source, text: e.title })) })
    if (r.web) chips.appendChild(h('span', { class: 'ak-chip', text: 'Web search' }))
    if (chips.childNodes.length) bub.appendChild(chips)
    if (r.warnings && r.warnings.length) bub.appendChild(h('details', { class: 'ak-data' }, h('summary', { text: 'Notes (' + r.warnings.length + ')' }),
      h('ul', null, r.warnings.map(function (w) { return h('li', { text: w }) }))))
    bub.appendChild(h('div', { class: 'ak-acts' }, h('button', { type: 'button', text: 'Copy', onclick: function (e) {
      var b = e.currentTarget
      try { navigator.clipboard.writeText(m.content).then(function () { b.textContent = 'Copied ✓' }) } catch (x) { /* no clipboard */ }
    } })))
    return h('div', { class: 'ak-a' }, h('span', { class: 'ak-av', 'aria-hidden': 'true', text: '✦' }), bub)
  }
  function welcome() {
    var r = route(), mk = market(), tabs = SUGG[mk].slice()
    if (r.symbol) tabs.unshift(['This stock', STOCK_Q.map(function (q) { return q.replace(/\{S\}/g, tick(r.symbol)) })])
    if (st.tab >= tabs.length) st.tab = 0
    var box = h('div', { style: 'display:flex;flex-direction:column;gap:10px' },
      h('div', { class: 'ak-hello' }, h('span', { class: 'ak-av', 'aria-hidden': 'true', text: '✦' }),
        h('div', null, h('b', { text: 'Ask EquityLens anything' }),
          h('p', { text: 'Any stock’s verdict, scores, forensics, fair value and entry decision, Top Picks, comparisons, Smart Money, results calendar, funds, IPOs, your portfolio, or the market today (India 🇮🇳 and US 🇺🇸). Answers come from EquityLens’s own data, with evidence and links to the right page.' }),
          h('span', { class: 'ak-ctx', text: st.contextCleared ? 'Context off — questions send no page/stock' : (mk === 'US' ? '🇺🇸 US market' : '🇮🇳 Indian market') + (r.symbol ? ' · on ' + tick(r.symbol) : r.page !== 'home' ? ' · on ' + r.page : '') }))))
    var tabBar = h('div', { class: 'ak-tabs', role: 'tablist', 'aria-label': 'Suggested questions' })
    tabs.forEach(function (t, i) {
      tabBar.appendChild(h('button', { type: 'button', role: 'tab', 'aria-selected': String(i === st.tab), class: i === st.tab ? 'ak-on' : '', text: t[0],
        onclick: function () { st.tab = i; render() } }))
    })
    if (r.symbol) box.appendChild(h('div', { class: 'ak-tools' }, h('span', { class: 'ak-lk-h', text: tick(r.symbol) + ' tools' }),
      STOCK_TOOLS.map(function (t) { return h('button', { type: 'button', class: 'ak-link', text: t[0], onclick: function () { goTo('stock/' + r.symbol + '/' + t[1]) } }) })))
    box.appendChild(tabBar)
    box.appendChild(h('div', { class: 'ak-sugg', role: 'tabpanel' }, tabs[st.tab][1].map(function (q, i) {
      return h('button', { type: 'button', style: 'animation-delay:' + i * 35 + 'ms', disabled: st.busy, text: q, onclick: function () { ask(q) } })
    })))
    return box
  }
  var streamBox = null
  function render() {
    body.textContent = ''
    if (!st.msgs.length && !st.busy) body.appendChild(welcome())
    st.msgs.forEach(function (m) { body.appendChild(m.role === 'user' ? h('div', { class: 'ak-q', text: m.content }) : answerEl(m)) })
    streamBox = null
    if (st.busy) {
      if (st.stream) {
        streamBox = h('div', { class: 'ak-bub' })
        body.appendChild(h('div', { class: 'ak-a' }, h('span', { class: 'ak-av', 'aria-hidden': 'true', text: '✦' }), streamBox))
        paintStream()
      }
      body.appendChild(h('div', { class: 'ak-a', role: 'status' }, h('span', { class: 'ak-av', 'aria-hidden': 'true', text: '✦' }),
        h('div', { class: 'ak-prog' }, h('div', { class: 'ak-prow' }, h('span', { class: 'ak-step', text: st.step || 'Generating…' }), h('b', { class: 'ak-pct', text: Math.round(st.pct) + '%' })),
          h('div', { class: 'ak-bar' }, h('i', { style: 'width:' + st.pct + '%' })))))
    }
    if (st.err) body.appendChild(h('div', { class: 'ak-err', role: 'alert', text: '⚠️ ' + st.err }))
    sendBtn.disabled = st.busy || !ta.value.trim()
    ta.disabled = st.busy
    if (st.busy) launch.appendChild(dot); else if (dot.parentNode) dot.parentNode.removeChild(dot)
    if (st.justDone) {                       // a finished answer: show its start, not its end
      st.justDone = false
      var all = body.querySelectorAll('.ak-q'), lastQ = all[all.length - 1]
      if (lastQ) { body.scrollTop = lastQ.offsetTop - 8; return }
    }
    body.scrollTop = (!st.msgs.length && !st.busy) ? 0 : body.scrollHeight
  }
  function paintStream() {
    if (!streamBox) return
    streamBox.textContent = ''
    streamBox.appendChild(rich(st.stream))
    streamBox.appendChild(h('span', { class: 'ak-cur', 'aria-hidden': 'true' }))
  }
  function paintProgress() {
    var p = body.querySelector('.ak-pct'), bar = body.querySelector('.ak-bar i'), stp = body.querySelector('.ak-step')
    if (p) p.textContent = Math.round(st.pct) + '%'
    if (bar) bar.style.width = st.pct + '%'
    if (stp) stp.textContent = st.step || 'Generating…'
  }

  // ---------------------------------------------------------------- ask
  var timer = null, raf = 0
  function ask(text, opts) {
    var q = String(text == null ? ta.value : text).trim()
    if (!q || st.busy) return
    st.msgs.push({ role: 'user', content: q }); ta.value = ''; ta.style.height = 'auto'
    st.busy = true; st.err = ''; st.stream = ''; st.pct = 2; st.step = 'Reading the question…'
    persist(); render()
    clearInterval(timer)
    timer = setInterval(function () {             // creeps forward between server steps; never past 95% until the answer is in
      var cap = st.stream ? 95 : 58
      if (st.pct < cap) { st.pct = Math.min(cap, st.pct + Math.max(0.3, (cap - st.pct) * 0.03)); paintProgress() }
    }, 400)
    var r = route(), pc = pageContext()
    var payload = { messages: st.msgs.slice(-10).map(function (m) { return { role: m.role, content: m.content } }),
      market: market(), page: st.contextCleared ? '' : pc.page, symbol: st.contextCleared ? '' : r.symbol,
      context: st.contextCleared ? null : pc, context_cleared: st.contextCleared,
      deep: st.deep, explain: (opts && opts.explain) || '',
      watch: watchSymbols(), language: st.lang }
    var result = null
    fetch('/api/ai/stream/ask', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
      .then(function (res) {
        if (res.status === 401) { window.dispatchEvent(new Event('eql-login')); throw new Error('Please sign in to EquityLens first.') }
        if (!res.ok) return res.json().catch(function () { return {} }).then(function (b) { throw new Error(b.detail || 'Request failed (' + res.status + ')') })
        var reader = res.body.getReader(), dec = new TextDecoder(), buf = ''
        function pump() {
          return reader.read().then(function (x) {
            if (x.done) return
            buf += dec.decode(x.value, { stream: true })
            var parts = buf.split('\n\n'); buf = parts.pop() || ''
            parts.forEach(function (part) {
              var line = part.split('\n').filter(function (l) { return l.indexOf('data:') === 0 })[0]
              if (!line) return
              var ev = JSON.parse(line.slice(5).trim())
              if (ev.type === 'error') throw new Error(ev.error || 'The answer failed')
              if (ev.type === 'status') { st.step = ev.text; if (ev.pct) st.pct = Math.max(st.pct, ev.pct); paintProgress() }
              if (ev.type === 'delta') {
                var first = !st.stream
                st.stream += ev.text
                st.pct = Math.max(st.pct, Math.min(95, 62 + st.stream.length / 45)); st.step = 'Writing the answer…'
                if (first) render()
                else if (!raf) raf = requestAnimationFrame(function () { raf = 0; if (!st.busy) return; paintStream(); paintProgress(); body.scrollTop = body.scrollHeight })
              }
              if (ev.type === 'done') result = ev.result
            })
            return pump()
          })
        }
        return pump()
      })
      .then(function () {
        if (!result) throw new Error('The answer stopped before it finished. Try again.')
        st.pct = 100; paintProgress()
        st.msgs.push({ role: 'assistant', content: result.text || st.stream, result: result })
      })
      .catch(function (e) { st.err = e.message || String(e); if (st.stream) st.msgs.push({ role: 'assistant', content: st.stream, result: { warnings: ['Stopped early: ' + st.err] } }) })
      .then(function () { clearInterval(timer); cancelAnimationFrame(raf); raf = 0; st.busy = false; st.stream = ''; st.justDone = true; persist(); render(); ta.focus() })
  }
  function newChat() { if (st.busy) return; st.msgs = []; st.err = ''; persist(); render(); ta.focus() }
  function pageQuestion() {
    var r = route(), mk = market()
    var q = r.symbol ? 'How is ' + tick(r.symbol) + ' doing this year and why?' :
      { dashboard: 'Explain today’s market dashboard', movers: 'Top gainers and losers today and why', news: 'Biggest news moving stocks today',
        fiidii: 'FII / DII flows this week — what do they say?', premarket: 'Explain today’s Pre-Market brief', heatmap: 'Which sectors are strongest today and why?',
        ipo: 'Which IPOs are open or coming up?', portfolio: 'How is my portfolio doing?', watch: 'How is my watchlist doing this week?',
        screener: 'How do I use the EquityLens screener?', rankings: 'How does EquityLens rank stocks?', funds: 'How do I compare mutual funds here?' }[r.page] ||
      (mk === 'US' ? 'Why is the US market moving today?' : 'Why is the Indian market moving today?')
    ta.value = q; ta.focus(); sendBtn.disabled = st.busy
  }
  function open(q) {
    if (!root.parentNode) document.body.appendChild(root)
    st.open = true; root.classList.add('ak-open')
    if (!st.settings) loadSettings()
    renderContext(); render()
    if (q) ta.value = q
    sendBtn.disabled = st.busy || !ta.value.trim()
    setTimeout(function () { ta.focus() }, 30)
  }
  function close() { st.open = false; root.classList.remove('ak-open'); launch.focus() }

  window.addEventListener('eql-ask', function (e) { open(e.detail && e.detail.question) })
  window.addEventListener('hashchange', function () { st.contextCleared = false; renderContext(); if (st.open && !st.msgs.length && !st.busy) { st.tab = 0; render() } })
  window.EQLAskAI = { open: open, close: close, ask: function (q) { open(); ask(q) } }

  function mount() {
    if (!document.getElementById('eql-askai-css')) {
      var l = document.createElement('link'); l.id = 'eql-askai-css'; l.rel = 'stylesheet'; l.href = '/askai.css?v=3'
      document.head.appendChild(l)
    }
    document.body.appendChild(root)
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount); else mount()
})()
