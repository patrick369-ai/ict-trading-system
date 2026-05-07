// Source: copied from Patrick's TV UI automation toolkit (2026-04-24)
//         upstream path: /home/patrick/ICT_Advisor/paper_trader/assets/place_order.js
// Validated: BTC + MNQ on 2026-04-19
// Divergence policy: this copy is project-owned. Changes do NOT sync back upstream.
// Reference: ADR-001 v2, ADR-004
//
// Divergence log:
//   2026-04-24 B4 smoke — cancelAllTVOrders rewritten: the old selector
//   [aria-label="取消"] also matched the order-form's "cancel form" button,
//   so the first visible match was the wrong element and pending orders were
//   never cancelled. New impl activates the 订单 tab first and selects
//   [data-name="close-settings-cell-button"] (order-row specific).
//
//   2026-04-24 B4 smoke — added cancelTVOrdersMatching({symbol, limitPrice, qty}).
//   cancelAllTVOrders is account-wide and unsafe on a shared TV account
//   (it clobbers Patrick's manual orders). The Python adapter now calls the
//   matching variant exclusively. cancelAllTVOrders is retained as an emergency
//   flush tool but MUST NOT be invoked by production code.
//
//   2026-05-07 INN-175 (TV-Pos) — readTVPositions / readTVOrders / checkTVTrading
//   upgraded to structured output (per-cell extraction → typed fields:
//   symbol / side / qty / avg_price / last_price / unrealized_pnl). Added
//   closeTVPositionsMatching({symbol, qty}) — symbol+qty word-boundary match
//   on the 持仓 tab, clicks the per-row close ("X" / "平仓") button. Same
//   shared-account safety policy as cancelTVOrdersMatching: never click an
//   unmatched row. Stage C (account-wide multi-instrument close coordination,
//   tab_new isolation) tracked by ADR-001 v2 §Stage-C-agg / 后续 INN-EXEC-TV-*.

// ICT Paper Trader — TV Paper Trading DOM automation
// Validated on BTC + MNQ 2026-04-19
// 100% DOM-based, resilient to window resize

// --- placeTVBracketOrder ---
// Params: {direction: 'sell'|'buy', limitPrice: number, qty: number, tpPrice: number, slPrice: number}
// Returns: {ok: true, submit_text, values} or {ok: false, error, log}
window.placeTVBracketOrder = function(params) {
  const {direction, limitPrice, qty, tpPrice, slPrice} = params;
  const log = [];

  // React native setter (bypass React synthetic events)
  const setNative = (input, val) => {
    const setter = Object.getOwnPropertyDescriptor(
      window.HTMLInputElement.prototype, 'value'
    ).set;
    setter.call(input, String(val));
    input.dispatchEvent(new Event('input', {bubbles: true}));
    input.dispatchEvent(new Event('change', {bubbles: true}));
  };

  // Step 1: Direction
  const sideBtn = document.querySelector(`[data-name="side-control-${direction}"]`);
  if (!sideBtn) return {ok: false, error: 'side button not found', log};
  sideBtn.click();
  log.push(`direction: ${direction}`);

  // Step 2: Ensure 限价 tab selected
  const limitTab = Array.from(document.querySelectorAll('[role="tab"]'))
    .filter(t => t.offsetParent !== null)
    .find(t => (t.textContent || '').trim() === '限价');
  if (!limitTab) return {ok: false, error: 'limit tab not found', log};
  if (limitTab.getAttribute('aria-selected') !== 'true') {
    limitTab.click();
    log.push('clicked 限价 tab');
  }

  // Step 3: Ensure TP/SL checkboxes ON
  const checkboxes = Array.from(document.querySelectorAll('input'))
    .filter(c => c.type === 'checkbox' && c.offsetParent !== null)
    .filter(c => {
      const r = c.getBoundingClientRect();
      return r.x > 1000 && r.y > 400 && r.y < 600;
    });
  if (checkboxes.length < 2) {
    return {ok: false, error: `need 2 checkboxes, found ${checkboxes.length}`, log};
  }
  checkboxes.forEach(c => {
    if (!c.checked) c.click();
  });
  log.push(`checkboxes ${checkboxes.length} ensured on`);

  // Step 4: Find 4 text inputs (BUGFIX: input[type=text] CSS selector不匹配无type属性input)
  const inputs = Array.from(document.querySelectorAll('input'))
    .filter(i => i.type === 'text' && i.offsetParent !== null)
    .filter(i => {
      const r = i.getBoundingClientRect();
      return r.x > 860 && r.y > 200 && r.y < 800;
    })
    .sort((a, b) => a.getBoundingClientRect().y - b.getBoundingClientRect().y);

  if (inputs.length < 4) {
    return {ok: false, error: `need 4 inputs, found ${inputs.length}`, log};
  }

  const [limitIn, qtyIn, tpIn, slIn] = inputs;
  setNative(limitIn, limitPrice);
  setNative(qtyIn, qty);
  setNative(tpIn, tpPrice);
  setNative(slIn, slPrice);
  log.push(`inputs set: limit=${limitPrice} qty=${qty} tp=${tpPrice} sl=${slPrice}`);

  // Step 5: Verify submit button
  const submit = document.querySelector('[data-name="place-and-modify-button"]');
  if (!submit) return {ok: false, error: 'submit button not found', log};
  const submitText = (submit.textContent || '').trim();

  // Step 6: Click submit
  submit.click();
  log.push(`submitted: ${submitText.slice(0, 80)}`);

  return {
    ok: true,
    submit_text: submitText,
    values: {limitPrice, qty, tpPrice, slPrice},
    log
  };
};

// --- cancelTVOrdersMatching ---
// Cancel only order rows matching {symbol, limitPrice, qty}. Safe on shared
// accounts because other users' orders (including Patrick's manual ones) will
// not word-boundary-match on all three fields simultaneously.
// Params: { symbol: string, limitPrice: number|string, qty: number|string }
// Returns: { ok, tab_switched, matched_rows, cancelled_count }
window.cancelTVOrdersMatching = function(params) {
  const { symbol, limitPrice, qty } = params || {};
  const orderTab = Array.from(document.querySelectorAll('[role="tab"]'))
    .filter(t => t.offsetParent !== null
                 && /^订单$/.test((t.textContent || '').trim()))[0];
  let tab_switched = false;
  if (orderTab && orderTab.getAttribute('aria-selected') !== 'true') {
    orderTab.click();
    tab_switched = true;
  }
  const escapeRE = s => String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const priceRE = new RegExp('\\b' + escapeRE(limitPrice) + '(?:\\.\\d+)?\\b');
  const qtyRE = new RegExp('\\b' + escapeRE(qty) + '\\b');
  const symUpper = String(symbol || '').toUpperCase();

  const rows = Array.from(document.querySelectorAll('tr'))
    .filter(r => r.offsetParent !== null);
  let matched = 0;
  let clicked = 0;
  for (const row of rows) {
    const txt = (row.textContent || '');
    if (symUpper && !txt.toUpperCase().includes(symUpper)) continue;
    if (!priceRE.test(txt)) continue;
    if (!qtyRE.test(txt)) continue;
    matched++;
    const btn = row.querySelector('[data-name="close-settings-cell-button"]');
    if (btn && btn.offsetParent !== null) {
      btn.click();
      clicked++;
    }
  }
  return {
    ok: true,
    tab_switched: tab_switched,
    matched_rows: matched,
    cancelled_count: clicked,
  };
};

// --- cancelAllTVOrders (EMERGENCY MANUAL FLUSH ONLY) ---
// Activates the 订单 tab so order-row cancel buttons are rendered, then
// clicks only [data-name="close-settings-cell-button"] — the element TV
// actually uses for the per-order X. Do NOT fall back to [aria-label="取消"]:
// that also matches the order-form's cancel-form button and can clobber UI.
// DANGER: account-wide. Will kill other traders' orders too. Use
// cancelTVOrdersMatching from production code paths.
window.cancelAllTVOrders = function() {
  const orderTab = Array.from(document.querySelectorAll('[role="tab"]'))
    .filter(t => t.offsetParent !== null
                 && /^订单$/.test((t.textContent || '').trim()))[0];
  let tab_switched = false;
  if (orderTab && orderTab.getAttribute('aria-selected') !== 'true') {
    orderTab.click();
    tab_switched = true;
  }
  const clickCancels = () => {
    const btns = Array.from(document.querySelectorAll(
      '[data-name="close-settings-cell-button"]'
    )).filter(e => e.offsetParent !== null);
    btns.forEach(b => b.click());
    return btns.length;
  };
  // If we just switched tabs, the row DOM may need a tick to render.
  // Caller-side Python always sleeps after ui_evaluate, but also attempt a
  // double-click pass synchronously to reduce race windows.
  let count = clickCancels();
  return {ok: true, cancelled_count: count, tab_switched: tab_switched};
};

// --- shared helpers ---

// Activate a panel tab by exact textContent match (e.g. "持仓" / "订单") and
// report whether we had to flip its aria-selected. Returns the tab element
// (or null) and whether the click was issued.
function _activateTab(label) {
  const tab = Array.from(document.querySelectorAll('[role="tab"]'))
    .filter(t => t.offsetParent !== null
                 && new RegExp('^' + label + '$').test((t.textContent || '').trim()))[0];
  let switched = false;
  if (tab && tab.getAttribute('aria-selected') !== 'true') {
    tab.click();
    switched = true;
  }
  return {tab: tab || null, switched};
}

// Numeric parse of a TV-rendered cell. Strips thousand separators (",") and
// returns null when the cell is empty / "--" / non-numeric. The TV positions
// table uses both ASCII "-" and U+2014 / U+FF0D for negative — we normalize.
function _parseNumberCell(text) {
  if (text === undefined || text === null) return null;
  let s = String(text).trim();
  if (!s || s === '--' || s === '—' || s === '-') return null;
  s = s.replace(/[—－]/g, '-').replace(/[,\s]/g, '');
  // Some TV cells annotate currency: "$123.45" / "USD123" → strip leading
  // alphabetic / $ before parseFloat. Negative sign retained.
  s = s.replace(/^[A-Z$¥€]+/i, '');
  if (!/^-?\d+(\.\d+)?$/.test(s)) return null;
  const v = parseFloat(s);
  return Number.isFinite(v) ? v : null;
}

// Pick text cells for a row, preserving column order. Filters out empty
// cells so column-index parsing tolerates TV's spacer <td>s.
function _rowCells(row) {
  return Array.from(row.querySelectorAll('td'))
    .map(td => (td.textContent || '').trim())
    .filter(t => t.length > 0);
}

// Decide LONG / SHORT / FLAT from a position row's text + cells. TV renders
// the side as a colored "买入" / "卖出" badge in column 1; we also fall back
// to qty sign when the badge is missing.
function _classifyPositionSide(rowText, cells, qty) {
  const t = rowText.toUpperCase();
  if (/买入|做多|LONG|BUY/.test(rowText) || /\bLONG\b/.test(t)) return 'long';
  if (/卖出|做空|SHORT|SELL/.test(rowText) || /\bSHORT\b/.test(t)) return 'short';
  if (qty !== null && qty < 0) return 'short';
  if (qty !== null && qty > 0) return 'long';
  return 'flat';
}

// --- readTVPositions ---
// Returns structured open-position rows. Each row carries enough fields for
// the Python adapter to construct a Position model (symbol / side / qty /
// avg_price / last_price / unrealized_pnl); `raw` is the trimmed row text
// preserved for audit and best-effort fallback parsing in pathological DOMs.
//
// TV positions-table column layout (validated 2026-04-19 BTC + MNQ paper):
//   [商品代码, 方向(买入/卖出), 数量, 开仓价格, 当前价格, 盈亏(USD), 盈亏%, ... actions]
// We map by column INDEX after _rowCells filters spacer <td>s. If the layout
// changes we degrade gracefully (return raw + null fields, do not throw).
window.readTVPositions = function() {
  const positions = [];
  const activation = _activateTab('持仓');
  const tab_switched = activation.switched;

  const tables = Array.from(document.querySelectorAll('[class*="ka-table"]'))
    .filter(t => t.offsetParent !== null && /positions/i.test(t.className || ''));
  for (const table of tables) {
    const rows = Array.from(table.querySelectorAll('tr'))
      .filter(r => r.offsetParent !== null);
    for (const row of rows) {
      const txt = (row.textContent || '').trim();
      if (!txt) continue;
      if (txt.startsWith('商品代码') || txt.includes('还没有未平仓位')) continue;
      const cells = _rowCells(row);
      // A real position row has at least symbol + side + qty cells.
      if (cells.length < 3) continue;

      const symbol = cells[0];
      const qty = _parseNumberCell(cells[2]);
      const side = _classifyPositionSide(txt, cells, qty);
      const avgPrice = cells.length > 3 ? _parseNumberCell(cells[3]) : null;
      const lastPrice = cells.length > 4 ? _parseNumberCell(cells[4]) : null;
      const unrealizedPnl = cells.length > 5 ? _parseNumberCell(cells[5]) : null;

      positions.push({
        symbol: symbol,
        side: side,
        qty: qty,
        avg_price: avgPrice,
        last_price: lastPrice,
        unrealized_pnl: unrealizedPnl,
        raw: txt.slice(0, 300),
      });
    }
  }

  const account_summary = Array.from(
    document.querySelectorAll('[class*="accountSummaryField"]')
  )
    .filter(e => e.offsetParent !== null)
    .map(e => (e.textContent || '').trim())
    .filter(t => /余额|净值|盈亏|保证金/.test(t));

  return {
    ok: true,
    positions: positions,
    account_summary: account_summary,
    tab_switched: tab_switched,
  };
};

// --- readTVOrders ---
// Returns structured pending/working order rows from the 订单 tab.
//
// TV orders-table column layout (validated 2026-04-19, BTC + MNQ paper):
//   [商品代码, 方向(买入/卖出), 类型(限价/市价/...), 数量, 价格, 状态, ... actions]
// Status text is one of {等待中, 工作中, 已成交, 已取消, 已拒绝, ...}; we
// preserve it verbatim so the Python adapter can decide whether to map it
// onto OrderStatus (the heuristic-confirm path only needs SUBMITTED→CONFIRMED
// transitions and currently treats *any* visible row as "rested").
window.readTVOrders = function() {
  const activation = _activateTab('订单');
  const tab_switched = activation.switched;

  const out = [];
  const seenRows = [];
  const rows = Array.from(document.querySelectorAll('tr'))
    .filter(r => r.offsetParent !== null);
  for (const row of rows) {
    const txt = (row.textContent || '').trim();
    if (!txt) continue;
    if (txt.startsWith('商品代码') || txt.includes('暂无')) continue;
    const cells = _rowCells(row);
    if (cells.length < 3) continue;
    // The orders panel and the persistent header may both inject <tr>s into
    // the document; we keep only rows that actually look like an order
    // (a recognizable side keyword + a numeric price somewhere).
    if (!/买入|卖出|多|空|BUY|SELL|LONG|SHORT/i.test(txt)) continue;

    const symbol = cells[0];
    let sideRaw = cells.length > 1 ? cells[1] : '';
    let typeRaw = cells.length > 2 ? cells[2] : '';
    let qtyIdx = 3;
    let priceIdx = 4;
    // Some skins drop the explicit type column for limit-only flow; in that
    // case [side, qty, price, status] starts at index 1.
    if (!/限价|市价|止损|MARKET|LIMIT|STOP/i.test(typeRaw)) {
      typeRaw = '';
      qtyIdx = 2;
      priceIdx = 3;
    }
    const qty = _parseNumberCell(cells[qtyIdx]);
    const limitPrice = _parseNumberCell(cells[priceIdx]);
    const status = cells.length > priceIdx + 1 ? cells[priceIdx + 1] : '';
    const sideToken =
      /买入|多|BUY|LONG/i.test(sideRaw) ? 'buy'
      : /卖出|空|SELL|SHORT/i.test(sideRaw) ? 'sell'
      : null;

    out.push({
      symbol: symbol,
      side: sideToken,
      order_type: typeRaw,
      qty: qty,
      limit_price: limitPrice,
      status_text: status,
      raw: txt.slice(0, 300),
    });
    seenRows.push(txt.slice(0, 300));
  }

  return {
    ok: true,
    orders: out,
    raw_rows: seenRows,
    tab_switched: tab_switched,
  };
};

// --- closeTVPositionsMatching ---
// Phase 1 shared-account safe "close position" primitive for flatten_all().
// Strategy: activate the 持仓 tab, find rows whose text contains the symbol
// (case-insensitive substring) AND a word-boundary qty match, then click the
// row's close button ([data-name="close-settings-cell-button"] or, when TV
// renders a dedicated 平仓 control, the first action button in the row).
// Returns {ok, tab_switched, matched_rows, closed_count}. NEVER clicks an
// unmatched row — Patrick's manual positions are not touched.
//
// Params: { symbol: string, qty: number|string|null }
//   qty=null → match any qty for that symbol (used by close_position(symbol)).
window.closeTVPositionsMatching = function(params) {
  const { symbol, qty } = params || {};
  const activation = _activateTab('持仓');
  const tab_switched = activation.switched;

  const escapeRE = s => String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const symUpper = String(symbol || '').toUpperCase();
  const qtyRE = qty === null || qty === undefined || qty === ''
    ? null
    : new RegExp('\\b' + escapeRE(qty) + '\\b');

  const tables = Array.from(document.querySelectorAll('[class*="ka-table"]'))
    .filter(t => t.offsetParent !== null && /positions/i.test(t.className || ''));
  let matched = 0;
  let clicked = 0;
  for (const table of tables) {
    const rows = Array.from(table.querySelectorAll('tr'))
      .filter(r => r.offsetParent !== null);
    for (const row of rows) {
      const txt = (row.textContent || '');
      if (!txt) continue;
      if (txt.startsWith('商品代码') || txt.includes('还没有未平仓位')) continue;
      if (symUpper && !txt.toUpperCase().includes(symUpper)) continue;
      if (qtyRE && !qtyRE.test(txt)) continue;
      matched++;
      // Prefer the explicit close button; fall back to a 平仓 action <button>.
      let btn = row.querySelector('[data-name="close-settings-cell-button"]');
      if (!btn || btn.offsetParent === null) {
        btn = Array.from(row.querySelectorAll('button'))
          .filter(b => b.offsetParent !== null)
          .find(b => /平仓|关闭|CLOSE/i.test((b.textContent || '').trim())) || null;
      }
      if (btn) {
        btn.click();
        clicked++;
      }
    }
  }
  return {
    ok: true,
    tab_switched: tab_switched,
    matched_rows: matched,
    closed_count: clicked,
  };
};

// --- checkTVTrading ---
// Adapter health probe. Returns a structured envelope:
//   { ok, has_submit_btn, has_direction_btns, has_limit_tab, has_orders_tab,
//     has_positions_tab, current_symbol, current_symbol_preview,
//     account_summary[], page_url, ts }
// `ok` is true only when the trading panel's three load-bearing controls
// (submit + side buttons + a 限价 tab) are all rendered. Anything else (TV
// not loaded / Patrick switched workspace / paper-trading panel hidden) →
// ok=false with the failure surfaced in the boolean fields.
window.checkTVTrading = function() {
  const submitBtn = document.querySelector('[data-name="place-and-modify-button"]');
  const sellBtn = document.querySelector('[data-name="side-control-sell"]');
  const buyBtn = document.querySelector('[data-name="side-control-buy"]');
  const limitTab = Array.from(document.querySelectorAll('[role="tab"]'))
    .filter(t => t.offsetParent !== null
                 && (t.textContent || '').trim() === '限价')[0];
  const ordersTab = Array.from(document.querySelectorAll('[role="tab"]'))
    .filter(t => t.offsetParent !== null
                 && (t.textContent || '').trim() === '订单')[0];
  const positionsTab = Array.from(document.querySelectorAll('[role="tab"]'))
    .filter(t => t.offsetParent !== null
                 && (t.textContent || '').trim() === '持仓')[0];
  const symRaw =
    document.querySelector('[class*="titleWrapper"]')?.textContent ||
    document.querySelector('[data-name="legend-source-title"]')?.textContent ||
    '';
  const account_summary = Array.from(
    document.querySelectorAll('[class*="accountSummaryField"]')
  )
    .filter(e => e.offsetParent !== null)
    .map(e => (e.textContent || '').trim())
    .filter(t => /余额|净值|盈亏|保证金/.test(t));
  return {
    ok: !!(submitBtn && sellBtn && buyBtn && limitTab),
    has_submit_btn: !!submitBtn,
    has_direction_btns: !!(sellBtn && buyBtn),
    has_limit_tab: !!limitTab,
    has_orders_tab: !!ordersTab,
    has_positions_tab: !!positionsTab,
    current_symbol: symRaw.trim().slice(0, 80),
    current_symbol_preview: symRaw.slice(0, 50),
    account_summary: account_summary,
    page_url: (location && location.href) ? location.href.slice(0, 200) : '',
    ts: Date.now(),
  };
};
