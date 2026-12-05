const fs = require('fs');
const src = fs.readFileSync('templates/dashboard.html', 'utf8');
const m = list = src.match(/<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/g);
const last = m[m.length - 1];
let js = last.replace(/^<script[^>]*>/, '').replace(/<\/script>$/, '');
js = js.replace(/\{\{\s*request\.user\.id[^}]*\}\}/g, '7');
js = js.replace(/\{%\s*url '[^']+'\s*%\}/g, '"/rfq/"');

function runScenario(drafts, sessionInit) {
  const store = {};
  const session = sessionInit || {};
  const replaced = [];
  global.window = global;
  global.localStorage = {
    getItem: k => (k in store ? store[k] : null),
    setItem: (k, v) => { store[k] = String(v); },
    removeItem: k => { delete store[k]; }
  };
  global.sessionStorage = {
    getItem: k => (k in session ? session[k] : null),
    setItem: (k, v) => { session[k] = String(v); },
    removeItem: k => { delete session[k]; }
  };
  global.location = { replace: u => replaced.push(u) };
  drafts.forEach(d => store[d.key] = JSON.stringify(d.val));
  eval(js);
  return replaced;
}

function draft(saved_at, extra) {
  return { key: null, val: Object.assign({ saved_at: Date.now() }, extra || {}) };
}

// 1. no drafts
console.log('scenario1:', runScenario([]));
// 2. RFQ draft for user 7
const s2 = runScenario([{ key: 'dpr_rfq_draft_u7', val: { saved_at: Date.now() } }]);
console.log('scenario2:', s2);
// 3. draft for another user
const s3 = runScenario([{ key: 'dpr_rfq_draft_u8', val: { saved_at: Date.now() } }]);
console.log('scenario3:', s3);
// 4. customer order draft newer
const s4 = runScenario([
  { key: 'dpr_rfq_draft_u7', val: { saved_at: Date.now() - 5000 } },
  { key: 'dpr_customer_order_draft_v1_u7', val: { saved_at: Date.now() } }
]);
console.log('scenario4:', s4);
// 5. stale draft only -> no redirect
const s5 = runScenario([{ key: 'dpr_rfq_draft_u7', val: { saved_at: Date.now() - 8 * 24 * 3600 * 1000 } }]);
console.log('scenario5:', s5);
// 6. same tab: session flag already set
const s6 = runScenario([{ key: 'dpr_rfq_draft_u7', val: { saved_at: Date.now() } }], { dpr_resume_handled_u7: '1' });
console.log('scenario6:', s6);
