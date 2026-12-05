import io, sys

def load(p):
    with io.open(p, 'r', encoding='utf-8', newline='') as f:
        return f.read()

def save(p, s):
    with io.open(p, 'w', encoding='utf-8', newline='') as f:
        f.write(s)

def nl_of(s):
    return '\r\n' if '\r\n' in s else '\n'

def rep(s, old, new, label):
    n = s.count(old)
    if n != 1:
        sys.exit('FAIL %s: found %d occurrences' % (label, n))
    return s.replace(old, new)

# ---------------------------------------------------------------- rfq_details
p = 'templates/rfq_details.html'
s = load(p)
nl = nl_of(s)
def ins(text):
    return text.replace('\n', nl)

anchor = """        try { return window.sessionStorage; } catch (e2) { return null; }
    }
})();
"""
add = """
/* Drafts are per user: several people sign in on the same machine, so an
   unfinished form must only ever be restored for the user who typed it. */
const RFQ_DRAFT_UID = '{{ request.user.id|default:"anon"|escapejs }}';
const RFQ_MODAL_STATE_KEY = 'dpr_rfq_modal_state_u' + RFQ_DRAFT_UID;
const RFQ_DRAFT_KEY = 'dpr_rfq_draft_u' + RFQ_DRAFT_UID;

/* Move drafts saved by the old (shared, non per-user) keys to this user's keys. */
(function migrateLegacyRfqDraft() {
    if (!RFQ_DRAFT_STORAGE) return;
    try {
        if (!RFQ_DRAFT_STORAGE.getItem(RFQ_DRAFT_KEY)) {
            const legacyDraft = RFQ_DRAFT_STORAGE.getItem('dpr_rfq_draft');
            if (legacyDraft) RFQ_DRAFT_STORAGE.setItem(RFQ_DRAFT_KEY, legacyDraft);
        }
        if (!RFQ_DRAFT_STORAGE.getItem(RFQ_MODAL_STATE_KEY)) {
            const legacyState = RFQ_DRAFT_STORAGE.getItem('dpr_rfq_modal_state');
            if (legacyState) RFQ_DRAFT_STORAGE.setItem(RFQ_MODAL_STATE_KEY, legacyState);
        }
        RFQ_DRAFT_STORAGE.removeItem('dpr_rfq_draft');
        RFQ_DRAFT_STORAGE.removeItem('dpr_rfq_modal_state');
    } catch (e) {}
})();
"""
s = rep(s, anchor, anchor + ins(add), 'rfq consts')

s = rep(s,
    "        RFQ_DRAFT_STORAGE.setItem('dpr_rfq_modal_state', JSON.stringify({ mode: mode, id: id }));",
    "        RFQ_DRAFT_STORAGE.setItem(RFQ_MODAL_STATE_KEY, JSON.stringify({ mode: mode, id: id }));",
    'rfq markRfqModalOpen')

s = rep(s,
    """        RFQ_DRAFT_STORAGE.removeItem('dpr_rfq_modal_state');
        RFQ_DRAFT_STORAGE.removeItem('dpr_rfq_draft');""",
    """        RFQ_DRAFT_STORAGE.removeItem(RFQ_MODAL_STATE_KEY);
        RFQ_DRAFT_STORAGE.removeItem(RFQ_DRAFT_KEY);""",
    'rfq clearRfqModalState')

s = rep(s,
    """        RFQ_DRAFT_STORAGE.setItem('dpr_rfq_draft', JSON.stringify(draft));
        RFQ_DRAFT_STORAGE.setItem('dpr_rfq_modal_state', JSON.stringify({ mode: 'add' }));""",
    """        RFQ_DRAFT_STORAGE.setItem(RFQ_DRAFT_KEY, JSON.stringify(draft));
        RFQ_DRAFT_STORAGE.setItem(RFQ_MODAL_STATE_KEY, JSON.stringify({ mode: 'add' }));""",
    'rfq saveRfqDraft')

old_restore = """    } else {
        const savedModalStateStr = RFQ_DRAFT_STORAGE ? RFQ_DRAFT_STORAGE.getItem('dpr_rfq_modal_state') : null;
        if (savedModalStateStr) {
            try {
                const savedState = JSON.parse(savedModalStateStr);
                if (savedState && savedState.mode === 'edit' && savedState.id) {
                    const rfq = rfqData.find(item => item.id === Number(savedState.id));
                    if (rfq) {
                        populateRfqForm(rfq);
                        bootstrap.Modal.getOrCreateInstance(document.getElementById('addRfqModal')).show();
                    } else {
                        clearRfqModalState();
                    }
                } else if (savedState && savedState.mode === 'add') {
                    resetRfqForm();
                    const draftStr = RFQ_DRAFT_STORAGE ? RFQ_DRAFT_STORAGE.getItem('dpr_rfq_draft') : null;
                    if (draftStr) {
                        try {
                            const draft = JSON.parse(draftStr);
                            if (draft && draft.saved_at && (Date.now() - draft.saved_at) > RFQ_DRAFT_MAX_AGE) {
                                clearRfqModalState();
                            } else {
                                restoreRfqDraft(draft);
                            }
                        } catch(e) {}
                    }
                    bootstrap.Modal.getOrCreateInstance(document.getElementById('addRfqModal')).show();
                }
            } catch(e) {
                clearRfqModalState();
            }
        }
    }"""

new_restore = """    } else {
        const savedModalStateStr = RFQ_DRAFT_STORAGE ? RFQ_DRAFT_STORAGE.getItem(RFQ_MODAL_STATE_KEY) : null;
        if (savedModalStateStr) {
            try {
                const savedState = JSON.parse(savedModalStateStr);
                if (savedState && savedState.mode === 'edit' && savedState.id) {
                    const rfq = rfqData.find(item => item.id === Number(savedState.id));
                    if (rfq) {
                        populateRfqForm(rfq);
                        bootstrap.Modal.getOrCreateInstance(document.getElementById('addRfqModal')).show();
                    } else {
                        clearRfqModalState();
                    }
                } else if (savedState && savedState.mode === 'add') {
                    const draftStr = RFQ_DRAFT_STORAGE ? RFQ_DRAFT_STORAGE.getItem(RFQ_DRAFT_KEY) : null;
                    let draft = null;
                    try {
                        draft = draftStr ? JSON.parse(draftStr) : null;
                    } catch(e) {
                        draft = null;
                    }
                    if (!draft || !draft.saved_at || (Date.now() - draft.saved_at) > RFQ_DRAFT_MAX_AGE) {
                        // Nothing (or nothing fresh) left to restore - do not pop an empty form.
                        clearRfqModalState();
                    } else {
                        resetRfqForm();
                        restoreRfqDraft(draft);
                        bootstrap.Modal.getOrCreateInstance(document.getElementById('addRfqModal')).show();
                    }
                }
            } catch(e) {
                clearRfqModalState();
            }
        }
    }"""
s = rep(s, old_restore, new_restore, 'rfq restore-on-load')

s = rep(s,
    "const QUOTATION_DRAFT_KEY = 'dpr_quotation_draft_v1';",
    "const QUOTATION_DRAFT_KEY = 'dpr_quotation_draft_v1_u' + '{{ request.user.id|default:\"anon\"|escapejs }}';",
    'quotation key')

q_anchor = "const QUOTATION_DRAFT_MAX_AGE = 7 * 24 * 60 * 60 * 1000;\n"
q_add = """
/* Keep quotation drafts per user as well, and adopt the old shared draft once. */
(function migrateLegacyQuotationDraft() {
    const store = quotationDraftStorage();
    if (!store) return;
    try {
        if (!store.getItem(QUOTATION_DRAFT_KEY)) {
            const legacyDraft = store.getItem('dpr_quotation_draft_v1');
            if (legacyDraft) store.setItem(QUOTATION_DRAFT_KEY, legacyDraft);
        }
        store.removeItem('dpr_quotation_draft_v1');
    } catch (e) {}
})();
"""
s = rep(s, q_anchor, q_anchor + ins(q_add), 'quotation migration')
save(p, s)
print('rfq_details.html patched')

# -------------------------------------------------------------- customer_order
p = 'templates/customer_order.html'
s = load(p)
nl = nl_of(s)
def ins2(text):
    return text.replace('\n', nl)

s = rep(s,
    "    var KEY = 'dpr_customer_order_draft_v1';",
    "    var KEY = 'dpr_customer_order_draft_v1_u' + '{{ request.user.id|default:\"anon\"|escapejs }}';",
    'co key')

co_anchor = "    function readDraft() {"
co_add = """    /* Adopt a draft saved by the old shared key once, then keep drafts per user. */
    (function migrateLegacyDraft() {
        var store = getStore();
        if (!store) return;
        try {
            if (!store.getItem(KEY)) {
                var legacyDraft = store.getItem('dpr_customer_order_draft_v1');
                if (legacyDraft) store.setItem(KEY, legacyDraft);
            }
            store.removeItem('dpr_customer_order_draft_v1');
        } catch (e) {}
    })();

"""
s = rep(s, co_anchor, ins2(co_add) + co_anchor, 'co migration')

s = rep(s,
    '        <a href="javascript:history.back()" class="btn btn-outline-light btn-sm">',
    '        <a href="javascript:history.back()" id="customerOrderBackBtn" class="btn btn-outline-light btn-sm">',
    'co back btn id')

co_listen_anchor = "    form.addEventListener('input', scheduleSave);"
co_listen_add = """    // Leaving through Back (Cancel) drops the unfinished entry, so it is not resumed.
    var backBtn = document.getElementById('customerOrderBackBtn');
    if (backBtn) {
        backBtn.addEventListener('click', clearDraft);
    }

"""
s = rep(s, co_listen_anchor, ins2(co_listen_add) + co_listen_anchor, 'co back btn listener')
save(p, s)
print('customer_order.html patched')

# -------------------------------------------------------------------- dashboard
p = 'templates/dashboard.html'
s = load(p)
nl = nl_of(s)
dash = """<script>
/* If the user was in the middle of Add RFQ, Add DPR or a quotation when the tab
   was closed (or the browser restarted), reopen that form instead of dropping
   them on the dashboard. Drafts are stored per user, so another user signing in
   on the same machine never resumes someone else's unfinished entry. */
(function () {
    var store, session;
    try {
        store = window.localStorage;
        session = window.sessionStorage;
    } catch (e) {
        return;
    }
    if (!store || !session) return;

    var userId = '{{ request.user.id|default:"anon"|escapejs }}';
    var MAX_AGE = 7 * 24 * 60 * 60 * 1000;

    // Only resume once per tab, so navigating back to the dashboard stays put.
    var handledKey = 'dpr_resume_handled_u' + userId;
    try {
        if (session.getItem(handledKey)) return;
        session.setItem(handledKey, '1');
    } catch (e) {
        return;
    }

    var candidates = [
        { key: 'dpr_quotation_draft_v1_u' + userId, url: "{% url 'rfq_details' %}" },
        { key: 'dpr_rfq_draft_u' + userId, url: "{% url 'rfq_details' %}" },
        { key: 'dpr_customer_order_draft_v1_u' + userId, url: "{% url 'customer_order' %}" }
    ];

    var best = null;
    candidates.forEach(function (item) {
        var draft = null;
        try {
            var raw = store.getItem(item.key);
            if (!raw) return;
            draft = JSON.parse(raw);
        } catch (e) {
            return;
        }
        if (!draft || !draft.saved_at) return;
        if ((Date.now() - draft.saved_at) > MAX_AGE) return;
        if (!best || draft.saved_at > best.saved_at) {
            best = { saved_at: draft.saved_at, url: item.url };
        }
    });

    if (!best) return;
    window.location.replace(best.url);
})();
</script>
"""
idx = s.rfind('{% endblock %}')
if idx == -1:
    sys.exit('FAIL dashboard endblock')
s = s[:idx] + dash.replace('\n', nl) + s[idx:]
save(p, s)
print('dashboard.html patched')
