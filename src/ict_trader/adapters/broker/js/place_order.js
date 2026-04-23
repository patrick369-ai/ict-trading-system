// Source: copied from Patrick's TV UI automation toolkit (2026-04-24)
//         upstream path: /home/patrick/ICT_Advisor/paper_trader/assets/place_order.js
// Validated: BTC + MNQ on 2026-04-19
// Divergence policy: this copy is project-owned. Changes do NOT sync back upstream.
// Reference: ADR-001 v2, ADR-004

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

// --- cancelAllTVOrders ---
window.cancelAllTVOrders = function() {
  const cancelBtns = Array.from(document.querySelectorAll('[aria-label="取消"]'))
    .filter(e => e.offsetParent !== null);
  const count = cancelBtns.length;
  cancelBtns.forEach(b => b.click());
  return {ok: true, cancelled_count: count};
};

// --- readTVPositions ---
// Returns array of current open positions
window.readTVPositions = function() {
  const positions = [];
  // Find positions table
  const tables = Array.from(document.querySelectorAll('[class*="ka-table"]'))
    .filter(t => t.offsetParent !== null && /positions/i.test(t.className || ''));
  for (const table of tables) {
    const rows = Array.from(table.querySelectorAll('tr'));
    for (const row of rows) {
      const txt = (row.textContent || '').trim();
      if (txt.startsWith('商品代码') || txt.includes('还没有未平仓位') || !txt) continue;
      // Parse row text — this is rough, real parse should use cells
      positions.push({raw: txt.slice(0, 300)});
    }
  }
  // Also check account summary for unrealized P&L
  const summary = Array.from(document.querySelectorAll('[class*="accountSummaryField"]'))
    .filter(e => e.offsetParent !== null)
    .map(e => (e.textContent || '').trim())
    .filter(t => /余额|净值|盈亏|保证金/.test(t));
  return {positions, account_summary: summary};
};

// --- readTVOrders ---
// Returns pending/active orders from 订单 tab
window.readTVOrders = function() {
  // Ensure 订单 tab active
  const orderTab = Array.from(document.querySelectorAll('[role="tab"]'))
    .filter(t => t.offsetParent !== null && /^订单$/.test((t.textContent || '').trim()))[0];
  if (orderTab && orderTab.getAttribute('aria-selected') !== 'true') {
    orderTab.click();
  }
  const rows = Array.from(document.querySelectorAll('tr'))
    .filter(r => r.offsetParent !== null)
    .map(r => (r.textContent || '').trim())
    .filter(r => r && !r.startsWith('商品代码') && !r.includes('暂无') && /MNQ|BTC/.test(r));
  return {orders: rows};
};

// --- health check ---
window.checkTVTrading = function() {
  const expectedSymbol = 'MNQ1!';
  const submitBtn = document.querySelector('[data-name="place-and-modify-button"]');
  const sellBtn = document.querySelector('[data-name="side-control-sell"]');
  const symbol = document.querySelector('[class*="titleWrapper"]')?.textContent || '';
  return {
    ok: !!(submitBtn && sellBtn),
    has_submit_btn: !!submitBtn,
    has_direction_btns: !!sellBtn,
    current_symbol_preview: symbol.slice(0, 50)
  };
};
