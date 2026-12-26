(() => {
  const $ = (s, el = document) => el.querySelector(s);
  const state = { data: null, sort: 'week', desc: true, sectors: new Set(), movers: false, q: '', selected: null };

  const SORT_DEFAULT_DESC = { day: true, earnings: false, vshigh: true, ret3m: true };
  const ZH_WEEK = ['星期日', '星期一', '星期二', '星期三', '星期四', '星期五', '星期六'];
  const EN_WEEK = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
  const EN_MON = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

  // ---------- formatting ----------
  const CUR_SYM = { USD: '$', EUR: '€', GBP: '£', GBp: '', JPY: '¥', HKD: 'HK$', CNY: '¥', SEK: 'kr', CHF: 'CHF ', BRL: 'R$' };
  function fmtPrice(v, cur) {
    if (v == null) return '—';
    if (cur === 'GBp') return v.toFixed(1) + 'p';
    const dec = (cur === 'JPY' || v >= 10000) ? 0 : 2;
    const s = v.toLocaleString('en-US', { minimumFractionDigits: dec, maximumFractionDigits: dec });
    const sym = CUR_SYM[cur] ?? (cur ? cur + ' ' : '');
    return sym + s;
  }
  function fmtPct(v, digits = 2) {
    if (v == null || Number.isNaN(v)) return '—';
    const sign = v > 0 ? '+' : '';
    return sign + v.toFixed(digits) + '%';
  }
  function cls(v, thresh = 0.0001) { return v == null ? 'flat' : v > thresh ? 'up' : v < -thresh ? 'down' : 'flat'; }
  function fmtCap(v, cur) {
    if (v == null) return '—';
    const units = [[1e12, 'T'], [1e9, 'B'], [1e6, 'M']];
    for (const [n, u] of units) if (v >= n) return fmtPrice(v / n, cur === 'GBp' ? 'GBP' : cur).replace(/p$/, '') + u;
    return fmtPrice(v, cur);
  }
  function fmtDate(iso) {
    if (!iso) return '—';
    const [y, m, d] = iso.split('-').map(Number);
    return `${m}月${d}日 · ${EN_MON[m - 1].slice(0, 3)} ${d}`;
  }
  function esc(s) { return String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }

  // ---------- sparkline ----------
  function sparkline(hist, w, h, cls, opts = {}) {
    if (!hist || hist.length < 2) return `<svg class="${cls}" viewBox="0 0 ${w} ${h}"></svg>`;
    const min = Math.min(...hist), max = Math.max(...hist), pad = 2;
    const rng = max - min || 1;
    const pts = hist.map((v, i) => [pad + (i / (hist.length - 1)) * (w - 2 * pad), pad + (1 - (v - min) / rng) * (h - 2 * pad)]);
    const d = pts.map((p, i) => (i ? 'L' : 'M') + p[0].toFixed(1) + ' ' + p[1].toFixed(1)).join('');
    const up = hist[hist.length - 1] >= hist[0];
    const color = up ? 'var(--up)' : 'var(--down)';
    const area = opts.area ? `<path d="${d}L${pts[pts.length - 1][0].toFixed(1)} ${h}L${pts[0][0].toFixed(1)} ${h}Z" fill="${color}" opacity="0.10"/>` : '';
    const base = opts.area ? `<line x1="0" x2="${w}" y1="${pts[0][1].toFixed(1)}" y2="${pts[0][1].toFixed(1)}" stroke="var(--rule)" stroke-dasharray="3 3"/>` : '';
    return `<svg class="${cls}" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none">${base}${area}<path d="${d}" fill="none" stroke="${color}" stroke-width="${opts.area ? 1.8 : 1.5}" stroke-linejoin="round" stroke-linecap="round"/><circle cx="${pts[pts.length - 1][0].toFixed(1)}" cy="${pts[pts.length - 1][1].toFixed(1)}" r="${opts.area ? 3 : 2}" fill="${color}"/></svg>`;
  }

  // ---------- data ----------
  const isMover = r => (r.moves || []).length > 0;
  const moveTags = r => (r.moves || []).map(k => { const v = k === 'day' ? r.changePct : r.ret1w; return `<span class="move-tag ${v >= 0 ? 'up' : 'down'}">${k === 'day' ? '单日' : '一周'}${v >= 0 ? '大涨' : '大跌'}</span>`; }).join('');
  const PREF = 'morning-brief-filter';
  function saveFilter() { try { localStorage.setItem(PREF, JSON.stringify({ sectors: [...state.sectors], movers: state.movers })); } catch (e) { /* storage is optional */ } }
  function loadFilter() {
    try {
      const p = JSON.parse(localStorage.getItem(PREF) || '{}');
      state.sectors = new Set((p.sectors || []).filter(k => state.data.sectors[k])); state.movers = p.movers === true;
    } catch (e) { /* start with everything */ }
  }
  function filtered() {
    const rows = state.data.rows.filter(r => {
      if (!state.q && state.sectors.size && !r.sectors.some(s => state.sectors.has(s))) return false;
      if (!state.q && state.movers && !isMover(r)) return false;
      if (state.q) {
        const q = state.q.toLowerCase();
        if (!(r.symbol.toLowerCase().includes(q) || (r.name || '').toLowerCase().includes(q) || (r.shortName || '').toLowerCase().includes(q) || r.subs.some(s => s.toLowerCase().includes(q)))) return false;
      }
      return true;
    });
    const key = { week: r => r.ret1w, day: r => r.changePct, earnings: r => r.daysToEarnings, vshigh: r => r.vsHigh, ret3m: r => r.ret3m }[state.sort];
    rows.sort((a, b) => {
      const av = key(a), bv = key(b);
      if (av == null && bv == null) return a.symbol.localeCompare(b.symbol);
      if (av == null) return 1; if (bv == null) return -1;
      return state.desc ? bv - av : av - bv;
    });
    return rows;
  }

  // ---------- render: header ----------
  function renderHeader() {
    const d = state.data;
    const gen = new Date(d.generatedAt);
    const asof = new Date(d.asOfDate + 'T00:00:00');
    $('#date-weekday').textContent = `${ZH_WEEK[asof.getDay()]} · ${EN_WEEK[asof.getDay()]}`;
    $('#date-full').textContent = `${asof.getFullYear()}年${asof.getMonth() + 1}月${asof.getDate()}日 · ${EN_MON[asof.getMonth()]} ${asof.getDate()}, ${asof.getFullYear()}`;
    const t = gen.toLocaleString('en-GB', { timeZone: 'Asia/Singapore', hour: '2-digit', minute: '2-digit', day: '2-digit', month: 'short' });
    $('#asof').textContent = `数据快照 · Snapshot ${t} (SGT) · ${d.rows.length} 家公司 companies`;
    const zd = x => { const t = new Date(x + 'T00:00:00'); return `${t.getMonth() + 1}月${t.getDate()}日`; }, ed = x => { const t = new Date(x + 'T00:00:00'); return `${EN_MON[t.getMonth()].slice(0, 3)} ${t.getDate()}`; };
    $('#refresh-line').textContent = `股价每个工作日早上自动更新 · 财报日历截至 ${zd(d.calendarAsOf)}，新闻每周一全部更新（上次 ${zd(d.analystAsOf)}），大涨大跌的公司当天更新 · Prices refresh weekday mornings; calendar as of ${ed(d.calendarAsOf)}, news refreshed weekly (last ${ed(d.analystAsOf)}), big movers daily`;
    if (d.api) {
      const usd = '$' + Math.max(0, d.api.left).toFixed(2);
      $('#refresh-line').textContent += ` · Perplexity API 余额约 ${usd}（估算）`;
      if (d.api.low || d.api.blocked) {
        const w = document.createElement('p');
        w.id = 'api-warning';
        w.style.cssText = 'margin:10px 0 0;padding:10px 14px;border:1.5px solid #b3362b;border-radius:4px;background:#fbeae7;color:#8f2219;font-weight:600;font-size:14px';
        w.append(d.api.blocked ? 'Perplexity API 拒绝了请求，余额可能已用完，新闻暂停更新。' : `Perplexity API 余额约 ${usd}，已低于 $10，请充值。`);
        const l = document.createElement('a');
        l.href = 'https://console.perplexity.ai/project/billing'; l.target = '_blank'; l.rel = 'noopener'; l.textContent = ' 去充值 ↗'; l.style.color = 'inherit';
        w.append(l); $('#refresh-line').after(w);
      }
    }
    $('#foot-generated').textContent = `生成于 · Generated ${gen.toLocaleString('en-GB', { timeZone: 'Asia/Singapore', dateStyle: 'medium', timeStyle: 'short' })} SGT`;
  }

  // ---------- render: KPIs ----------
  function renderKpis(rows) {
    const withChg = rows.filter(r => r.changePct != null);
    const up = withChg.filter(r => r.changePct > 0).length, down = withChg.filter(r => r.changePct < 0).length;
    const withWk = rows.filter(r => r.ret1w != null);
    const best = withWk.filter(r => r.ret1w > 0).sort((a, b) => b.ret1w - a.ret1w)[0];
    const worst = withWk.filter(r => r.ret1w < 0).sort((a, b) => a.ret1w - b.ret1w)[0];
    const wk = r => r.wkFrom && r.wkTo ? ` · ${r.wkFrom.slice(5).replace('-', '/')}–${r.wkTo.slice(5).replace('-', '/')}` : '';
    const soon = rows.filter(r => r.daysToEarnings != null && r.daysToEarnings >= 0 && r.daysToEarnings <= 7).sort((a, b) => a.daysToEarnings - b.daysToEarnings);
    const scopeZh = state.q ? '搜索结果' : (state.sectors.size === 0 ? '全部覆盖' : state.sectors.size <= 2 ? [...state.sectors].map(k => state.data.sectors[k].zh).join(' + ') : `已选 ${state.sectors.size} 个板块`) + (state.movers ? ' · 大涨大跌' : '');
    const kpi = (label, value, sub, c = '') => `<div class="kpi"><div class="k-label">${label}</div><div class="k-value ${c}">${value}</div><div class="k-sub">${sub}</div></div>`;
    $('#kpis').innerHTML = [
      kpi('涨跌家数 · Breadth', `<span class="up">${up}</span> <span class="muted" style="font-size:18px">/</span> <span class="down">${down}</span>`, `${scopeZh} · ${withChg.length} 家有报价 · quoted`),
      best ? kpi('一周最大涨幅 · Top gainer (1W)', `${esc(best.symbol)} ${fmtPct(best.ret1w)}`, esc(best.shortName) + wk(best), 'up') : kpi('一周最大涨幅 · Top gainer (1W)', '—', '没有上涨的公司 · none up'),
      worst ? kpi('一周最大跌幅 · Top loser (1W)', `${esc(worst.symbol)} ${fmtPct(worst.ret1w)}`, esc(worst.shortName) + wk(worst), 'down') : kpi('一周最大跌幅 · Top loser (1W)', '—', '没有下跌的公司 · none down'),
      kpi('一周内财报 · Earnings ≤7d', String(soon.length), soon.length ? soon.slice(0, 4).map(r => r.symbol).join(', ') + (soon.length > 4 ? ` +${soon.length - 4}` : '') : '未来 7 天无财报 · none scheduled'),
    ].join('');
  }

  // ---------- render: chips ----------
  function renderChips() {
    const d = state.data;
    const pool = state.movers ? d.rows.filter(isMover) : d.rows, counts = { all: pool.length };
    for (const r of pool) for (const s of r.sectors) counts[s] = (counts[s] || 0) + 1;
    const on = k => k === 'all' ? state.sectors.size === 0 : state.sectors.has(k);
    const chip = (k, zh, en) => `<button class="chip ${on(k) ? 'active' : ''}" data-sector="${k}" aria-pressed="${on(k)}">${zh} <span style="opacity:.7">${en}</span><small>${counts[k] || 0}</small></button>`;
    $('#sector-chips').innerHTML = chip('all', '全部', 'All') + Object.entries(d.sectors).map(([k, v]) => chip(k, v.zh, v.en)).join('') + '<span class="chip-hint">可多选 · Pick several</span>';
    const n = d.rows.filter(r => isMover(r) && (!state.sectors.size || r.sectors.some(s => state.sectors.has(s)))).length;
    $('#mover-btn').innerHTML = `只看大涨大跌 (${n}) <small>Big movers</small>`;
    $('#mover-btn').classList.toggle('active', state.movers); $('#mover-btn').setAttribute('aria-pressed', state.movers);
  }

  // ---------- render: table ----------
  function renderTable(rows) {
    const tb = $('#tbody');
    $('#empty').hidden = rows.length > 0;
    tb.innerHTML = rows.map(r => {
      const earnCls = r.daysToEarnings != null && r.daysToEarnings <= 7 && r.daysToEarnings >= 0 ? 'earn-soon' : '';
      const sectorTag = state.sectors.size !== 1 ? `<span class="sec-tag">${esc(state.data.sectors[r.sectors[0]].en)}</span>` : '';
      return `<tr data-sym="${esc(r.symbol)}" class="${state.selected === r.symbol ? 'selected' : ''}">
        <td class="col-name"><div class="tk">${esc(r.symbol)}<span class="cur">${esc(r.currency || '')}</span>${sectorTag}${moveTags(r)}</div><div class="nm">${esc(r.shortName !== r.symbol ? r.shortName : r.name)}</div></td>
        <td class="num"><div class="price">${fmtPrice(r.price, r.currency)}</div><div class="earn-sub">${r.staleSince ? `<span class="stale-tag" title="行情源自该日起未再更新，可能已退市、更名或转板 · The data feed has not updated this quote since that date (delisted, renamed or moved)">停更 · stale ${esc(r.staleSince.slice(2))}</span>` : r.marketStatus === 'open' ? '交易中 · live' : r.marketStatus === 'pre_market' ? '盘前 · pre' : r.marketStatus === 'after_hours' ? '盘后 · post' : '收盘 · close'}</div></td>
        <td class="num"><span class="pill ${cls(r.ret1w)}">${fmtPct(r.ret1w)}</span></td>
        <td class="num"><span class="delta ${cls(r.changePct)}">${fmtPct(r.changePct)}</span></td>
        <td class="col-spark"><div class="spark-cell">${sparkline(r.hist, 96, 28, 'spark')}<span class="spark-ret delta ${cls(r.ret3m)}">${fmtPct(r.ret3m, 1)}</span></div></td>
        <td class="num"><span class="delta ${r.vsHigh != null && r.vsHigh > -5 ? 'up' : 'down'}" style="${r.vsHigh != null && r.vsHigh <= -5 ? 'color:var(--ink-2)' : ''}">${fmtPct(r.vsHigh, 1)}</span></td>
        <td class="col-earn ${earnCls}">${r.nextEarnings ? `<div class="earn-date">${fmtDate(r.nextEarnings)}</div><div class="earn-sub">${r.daysToEarnings != null ? (r.daysToEarnings === 0 ? '今日 · today' : r.daysToEarnings + ' 天 · days') : ''}${r.fiscalPeriod ? ' · ' + esc(r.fiscalPeriod) : ''}${r.earningsEst ? '<br>预估 · est.' : ''}</div>` : '<span class="muted">—</span>'}</td>
      </tr>`;
    }).join('');
  }

  // ---------- render: spotlight ----------
  function renderSpotlight() {
    const el = $('#spotlight');
    const r = state.data.rows.find(x => x.symbol === state.selected);
    if (!r) { el.innerHTML = '<div class="spot-empty">点击左侧任一公司查看详情<br /><span>Select a stock to see the spotlight</span></div>'; return; }
    const hist = r.hist || [];
    const hMin = hist.length ? Math.min(...hist) : null, hMax = hist.length ? Math.max(...hist) : null;
    const pos = (v, lo, hi) => Math.max(0, Math.min(100, ((v - lo) / ((hi - lo) || 1)) * 100));
    const tags = r.sectors.map((s, i) => { const sec = state.data.sectors[s]; const sub = r.subs[i] && r.subs[i] !== sec.en ? ` · ${esc(r.subs[i])}` : ''; return `<span class="sec-tag">${esc(sec.zh)} ${esc(sec.en)}${sub}</span>`; }).join('');

    const mkt = r.symbol.includes('.') ? r.symbol.split('.').pop() : 'US';
    const m = r.moveReason, mUp = m && ((m.kind === 'day' ? r.changePct : r.ret1w) || 0) >= 0;
    const moveLine = m ? `<p class="n-take"><b>${m.kind === 'day' ? '单日' : '一周'}${mUp ? '大涨' : '大跌'}${m.kind === 'day' ? '（' + esc(m.day.slice(5)) + '）' : ''}：</b>${m.zh ? `${esc(m.zh)}${m.date ? `（${esc(m.date.slice(5))}）` : ''} <a class="n-src" href="${esc(m.url)}" target="_blank" rel="noopener">${esc(m.source)} ↗</a>` : '没找到公开原因 · No public reason found'}</p>` : '';
    const newsList = (r.news || []).length ? `<ol class="news">${r.news.map(x => `<li><div class="n-meta"><span class="n-date">${esc((x.date || '').slice(5))}</span>${x.tag ? `<span class="n-tag">${esc(x.tag)}</span>` : ''}</div><div class="n-body">${esc(x.zh)}${x.url ? ` <a class="n-src" href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.source || '来源')} ↗</a>` : ''}</div></li>`).join('')}</ol>` : '<p class="spot-note">近三周没有查到重要的公开新闻。<br/>No material public news found in the past three weeks.</p>';
    const newsSec = `<div class="spot-sec news-sec"><h3><span>近期动态 · 驱动因素</span><span>What moved it</span></h3>${moveLine}${newsList}<div class="n-foot">${r.newsUpdated ? '查询于 ' + esc(r.newsUpdated) + ' · ' : ''}AI 据公开新闻整理，引用前请点击来源核对 · AI summary of public news, check the source before quoting</div></div>`;
    el.innerHTML = `
      <div class="spot-kicker">聚焦 · Spotlight</div>
      <div class="spot-head">
        <div><div class="spot-title">${esc(r.symbol)}</div><div class="spot-name">${esc(r.name || r.shortName)}</div><div class="spot-tags">${tags}</div></div>
        <div class="spot-price"><div class="p">${fmtPrice(r.price, r.currency)}</div><div class="d delta ${cls(r.changePct)}">${r.change != null ? (r.change > 0 ? '+' : '') + fmtPrice(Math.abs(r.change), r.currency).replace(/^([^\d-]*)/, r.change < 0 ? '-$1' : '$1') : ''} (${fmtPct(r.changePct)})</div><div class="earn-sub">一周 1W <span class="delta ${cls(r.ret1w)}">${fmtPct(r.ret1w)}</span> · 市值 Mkt cap ${fmtCap(r.marketCap, r.currency)}</div></div>
      </div>
      <div class="spot-sec"><h3><span>三个月走势</span><span>3‑month · ${fmtPct(r.ret3m, 1)}</span></h3>${sparkline(hist, 340, 90, 'bigspark', { area: true })}<div class="spark-axis"><span>${esc((r.histDates || [])[0] || '')} · 低 low ${fmtPrice(hMin, r.currency)}</span><span>高 high ${fmtPrice(hMax, r.currency)} · ${esc((r.histDates || [])[1] || '')}</span></div></div>
      <div class="spot-sec"><h3><span>52 周区间</span><span>52‑week range</span></h3>
        <div class="range"><div class="fill" style="left:0;width:100%"></div><div class="dot" style="left:${r.yearLow != null && r.yearHigh != null ? pos(r.price, r.yearLow, r.yearHigh) : 50}%"></div></div>
        <div class="range-labels"><span>低 Low <b>${fmtPrice(r.yearLow, r.currency)}</b></span><span>距高点 vs high <b class="delta ${cls(r.vsHigh)}">${fmtPct(r.vsHigh, 1)}</b></span><span>高 High <b>${fmtPrice(r.yearHigh, r.currency)}</b></span></div></div>
      <div class="spot-sec"><h3><span>下次财报</span><span>Next earnings</span></h3>
        <div class="stat-grid">
          <div class="stat"><div class="s-l">日期 · Date</div><div class="s-v">${r.nextEarnings ? fmtDate(r.nextEarnings) : '—'}</div><div class="s-s">${r.daysToEarnings != null ? (r.daysToEarnings === 0 ? '今日 · today' : r.daysToEarnings + ' 天后 · in ' + r.daysToEarnings + 'd') : '未排期 · not scheduled'}${r.earningsEst ? ' · 预估' : ''}</div></div>
          <div class="stat"><div class="s-l">时间 · Time</div><div class="s-v">${esc(r.earningsTime || '—')}</div><div class="s-s">美东 · ET</div></div>
          <div class="stat"><div class="s-l">财季 · Period</div><div class="s-v">${esc(r.fiscalPeriod || '—')}</div><div class="s-s">公司财年 · fiscal</div></div>
        </div></div>
      ${newsSec}
      <p class="spot-note">市场状态与价格以数据快照时间为准。<br/>Prices are as of the snapshot time.</p>`;
  }

  // ---------- main render ----------
  function render() {
    const rows = filtered();
    if (!state.selected || !rows.some(r => r.symbol === state.selected)) {
      const mover = rows.filter(r => r.ret1w != null).sort((a, b) => Math.abs(b.ret1w) - Math.abs(a.ret1w))[0];
      state.selected = mover ? mover.symbol : (rows[0] && rows[0].symbol) || null;
    }
    renderKpis(rows);
    renderChips();
    renderTable(rows);
    renderSpotlight();
    $('#dir-btn').innerHTML = state.desc ? '↓ 降序 <small>Desc</small>' : '↑ 升序 <small>Asc</small>';
    document.querySelectorAll('#sort-seg button').forEach(b => b.classList.toggle('active', b.dataset.sort === state.sort));
    if (state.selected) history.replaceState(null, '', '#' + state.selected);
  }

  function renderUnlisted() {
    const d = state.data;
    const parts = Object.entries(d.unlisted).map(([k, list]) => `<div class="ul-row"><div class="ul-sec">${esc(d.sectors[k].zh)} ${esc(d.sectors[k].en)}</div><div class="ul-list">${list.map(x => `<span>${esc(x)}</span>`).join('')}</div></div>`);
    if (d.stale && d.stale.length) parts.push(`<div class="ul-row"><div class="ul-sec">报价停更 Stale quote</div><div class="ul-list">${d.stale.map(x => `<span>${esc(x)}</span>`).join('')}</div></div>`);
    if (d.missing && d.missing.length) parts.push(`<div class="ul-row"><div class="ul-sec">无报价 No quote</div><div class="ul-list">${d.missing.map(x => `<span>${esc(x)}</span>`).join('')}</div></div>`);
    $('#unlisted').innerHTML = parts.join('');
  }

  // ---------- events ----------
  $('#sort-seg').addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    if (state.sort === b.dataset.sort) state.desc = !state.desc; else { state.sort = b.dataset.sort; state.desc = SORT_DEFAULT_DESC[state.sort]; }
    render();
  });
  $('#dir-btn').addEventListener('click', () => { state.desc = !state.desc; render(); });
  $('#sector-chips').addEventListener('click', e => { const b = e.target.closest('.chip'); if (!b) return;
    const k = b.dataset.sector;
    if (k === 'all') state.sectors.clear(); else if (!state.sectors.delete(k)) state.sectors.add(k);
    if (state.sectors.size === Object.keys(state.data.sectors).length) state.sectors.clear();
    state.selected = null; saveFilter(); render(); });
  $('#mover-btn').addEventListener('click', () => { state.movers = !state.movers; state.selected = null; saveFilter(); render(); });
  $('#search').addEventListener('input', e => { state.q = e.target.value.trim(); render(); });
  $('#tbody').addEventListener('click', e => { const tr = e.target.closest('tr'); if (!tr) return; state.selected = tr.dataset.sym; renderTable(filtered()); renderSpotlight(); history.replaceState(null, '', '#' + state.selected); if (window.innerWidth <= 1080) $('#spotlight').scrollIntoView({ behavior: 'smooth', block: 'start' }); });
  $('#color-btn').addEventListener('click', () => {
    const cn = document.body.classList.toggle('cn-colors');
    $('#color-btn').innerHTML = cn ? '红涨绿跌 <small>CN colours</small>' : '绿涨红跌 <small>US colours</small>';
  });

  // ---------- boot ----------
  fetch('data.json?v=' + Date.now()).then(r => r.json()).then(d => {
    state.data = d; loadFilter();
    const h = decodeURIComponent(location.hash.slice(1));
    if (h && d.rows.some(r => r.symbol === h)) state.selected = h;
    renderHeader(); renderUnlisted(); render();
  }).catch(err => {
    $('#asof').textContent = '数据加载失败 · Failed to load data';
    $('#tbody').innerHTML = `<tr><td colspan="7" class="empty">无法读取 data.json · Could not load data.json (${esc(err.message)})</td></tr>`;
  });
})();
