/* Global searchable dropdown for native <select> elements.
 *
 * The original <select> stays in the DOM (so form posts, `required` validation,
 * `form="..."` associations and all existing page scripts keep working). A
 * searchable panel drives it and mirrors its state.
 *
 * Optional attributes on a <select>:
 *   data-add-new-url="/region-details/"   -> shows "+ Add New ..." (opens in a new tab)
 *   data-add-new-label="Region"
 *   data-placeholder="Select Region"      -> label shown when nothing is picked
 *   data-dpr-searchable="off"             -> leave this select untouched
 */
(function () {
    'use strict';

    var openApi = null;
    var panelSeq = 0;

    function textOf(opt) {
        return (opt.textContent || '').replace(/\s+/g, ' ').trim();
    }

    function closeOpen() {
        if (openApi) openApi.close();
    }

    function enhance(sel) {
        if (!sel || sel.tagName !== 'SELECT') return;
        if (sel.dataset.dprSelectReady === '1') return;
        if (sel.multiple || sel.size > 1) return;
        if (sel.dataset.dprSearchable === 'off') return;
        // Dropdowns that already ship their own custom control.
        if (sel.dataset.enhanced === 'true') return;
        if (sel.classList.contains('supplier-dropdown')) return;
        if (sel.closest('.user-multi-select-container')) return;
        if (sel.closest('.dpr-select')) return;
        var cls = sel.className || '';
        if (!/\bform-select\b|\bform-control\b/.test(cls)) return;

        var inGroup = !!sel.closest('.input-group');

        var wrap = document.createElement('div');
        wrap.className = 'dpr-select' + (inGroup ? ' dpr-select-in-group' : '');

        // Keep explicit sizing on the wrapper instead of the (now invisible) select.
        ['width', 'minWidth', 'maxWidth', 'flex'].forEach(function (prop) {
            if (sel.style[prop]) {
                wrap.style[prop] = sel.style[prop];
                sel.style[prop] = '';
            }
        });

        var trigger = document.createElement('div');
        trigger.className = 'dpr-select-trigger ' + (/\bform-select\b/.test(cls) ? 'form-select' : 'form-control');
        ['form-select-sm', 'form-select-lg', 'form-control-sm', 'form-control-lg'].forEach(function (c) {
            if (sel.classList.contains(c)) trigger.classList.add(c);
        });
        trigger.tabIndex = 0;
        trigger.setAttribute('role', 'combobox');
        trigger.setAttribute('aria-haspopup', 'listbox');
        trigger.setAttribute('aria-expanded', 'false');
        trigger.setAttribute('aria-autocomplete', 'none');

        var label = document.createElement('span');
        label.className = 'dpr-select-label';
        var caret = document.createElement('i');
        caret.className = 'bi bi-chevron-down dpr-select-caret';
        trigger.appendChild(label);
        trigger.appendChild(caret);

        var panel = document.createElement('div');
        panel.className = 'dpr-select-panel';
        panel.id = 'dpr-select-panel-' + (++panelSeq);
        trigger.setAttribute('aria-controls', panel.id);

        var searchBox = document.createElement('div');
        searchBox.className = 'dpr-select-search';
        var searchInput = document.createElement('input');
        searchInput.type = 'text';
        searchInput.className = 'form-control form-control-sm dpr-select-search-input';
        searchInput.placeholder = sel.dataset.searchPlaceholder || 'Search...';
        searchInput.autocomplete = 'off';
        searchBox.appendChild(searchInput);

        var optionsEl = document.createElement('div');
        optionsEl.className = 'dpr-select-options';
        optionsEl.setAttribute('role', 'listbox');

        panel.appendChild(searchBox);
        panel.appendChild(optionsEl);

        if (sel.dataset.addNewUrl) {
            var addLink = document.createElement('a');
            addLink.className = 'dpr-select-addnew';
            addLink.href = sel.dataset.addNewUrl;
            addLink.target = '_blank';
            addLink.rel = 'noopener';
            addLink.innerHTML = '<i class="bi bi-plus-circle"></i><span>Add New ' +
                (sel.dataset.addNewLabel || '').replace(/</g, '&lt;') + '</span>';
            panel.appendChild(addLink);
        }

        // Put the select inside the wrapper (keeps its name/form attribute intact).
        sel.parentNode.insertBefore(wrap, sel);
        wrap.appendChild(sel);
        wrap.appendChild(trigger);
        sel.classList.add('dpr-select-native');
        sel.setAttribute('tabindex', '-1');
        var modalHost = sel.closest('.modal');
        (modalHost || document.body).appendChild(panel);
        if (!window._dprSelectFocusGuard) {
            window._dprSelectFocusGuard = true;
            document.addEventListener('focusin', function (e) {
                if (e.target && e.target.closest && e.target.closest('.dpr-select-panel')) {
                    e.stopImmediatePropagation();
                }
            }, true);
        }
        panel.addEventListener('focusin', function (e) {
            e.stopPropagation();
        });

        sel.dataset.dprSelectReady = '1';

        var highlight = -1;
        var api = { sel: sel, open: open, close: close, reposition: position };

        function placeholderText() {
            if (sel.dataset.placeholder) return sel.dataset.placeholder;
            var first = sel.options[0];
            if (first && first.value === '' && textOf(first)) return textOf(first);
            return 'Select';
        }

        function renderLabel() {
            var opt = sel.options[sel.selectedIndex];
            var text = opt ? textOf(opt) : '';
            var hasValue = !!sel.value;
            label.textContent = hasValue ? text : (text || placeholderText());
            label.classList.toggle('dpr-select-placeholder', !hasValue);
            trigger.title = label.textContent;
        }

        function sync() {
            var hidden = sel.hidden || sel.style.display === 'none' || sel.classList.contains('d-none');
            wrap.classList.toggle('d-none', hidden);
            trigger.classList.toggle('disabled', !!sel.disabled);
            trigger.setAttribute('aria-disabled', sel.disabled ? 'true' : 'false');
            trigger.classList.toggle('is-invalid', sel.classList.contains('is-invalid'));
            trigger.classList.toggle('is-valid', sel.classList.contains('is-valid'));
            renderLabel();
        }

        function rebuildOptions() {
            optionsEl.innerHTML = '';
            var q = (searchInput.value || '').trim().toLowerCase();
            var shown = 0;
            for (var i = 0; i < sel.options.length; i++) {
                var opt = sel.options[i];
                var txt = textOf(opt);
                if (q && txt.toLowerCase().indexOf(q) === -1) continue;
                var item = document.createElement('div');
                item.className = 'dpr-select-option';
                item.setAttribute('role', 'option');
                item.dataset.index = String(i);
                item.textContent = txt;
                if (i === sel.selectedIndex) item.classList.add('selected');
                if (opt.disabled) item.classList.add('disabled');
                optionsEl.appendChild(item);
                shown++;
            }
            if (!shown) {
                var none = document.createElement('div');
                none.className = 'dpr-select-empty';
                none.textContent = 'No match found';
                optionsEl.appendChild(none);
            }
            highlight = -1;
        }

        function position() {
            if (!panel.classList.contains('dpr-select-panel-open')) return;
            var r = trigger.getBoundingClientRect();
            if (r.width === 0 && r.height === 0) { close(); return; }
            var width = Math.min(Math.max(r.width, 240), 460);
            panel.style.width = width + 'px';
            panel.style.left = Math.max(8, Math.min(r.left, window.innerWidth - width - 8)) + 'px';
            var h = panel.offsetHeight || 260;
            var below = window.innerHeight - r.bottom;
            if (below < h + 8 && r.top > below) {
                panel.style.top = Math.max(8, r.top - h - 2) + 'px';
            } else {
                panel.style.top = (r.bottom + 2) + 'px';
            }
        }

        function open() {
            if (sel.disabled) return;
            if (openApi && openApi.sel !== sel) openApi.close();
            sync();
            searchInput.value = '';
            rebuildOptions();
            panel.classList.add('dpr-select-panel-open');
            trigger.setAttribute('aria-expanded', 'true');
            openApi = api;
            position();
            searchInput.focus();
            setTimeout(function () { searchInput.focus(); }, 0);
        }

        function close() {
            if (panel.classList.contains('dpr-select-panel-open')) {
                panel.classList.remove('dpr-select-panel-open');
                trigger.setAttribute('aria-expanded', 'false');
            }
            if (openApi && openApi.sel === sel) openApi = null;
        }

        function choose(item) {
            var idx = parseInt(item.dataset.index, 10);
            if (isNaN(idx)) return;
            var opt = sel.options[idx];
            if (!opt || opt.disabled) return;
            if (sel.selectedIndex !== idx) {
                sel.selectedIndex = idx;
                sel.dispatchEvent(new Event('change', { bubbles: true }));
            }
            sync();
            close();
        }

        trigger.addEventListener('click', function (e) {
            e.preventDefault();
            e.stopPropagation();
            if (panel.classList.contains('dpr-select-panel-open')) close();
            else open();
        });

        trigger.addEventListener('keydown', function (e) {
            if (e.key === 'Enter' || e.key === ' ' || e.key === 'ArrowDown') {
                e.preventDefault();
                open();
            } else if (e.key === 'Escape') {
                close();
            }
        });

        searchInput.addEventListener('mousedown', function (e) {
            e.stopPropagation();
        });
        searchInput.addEventListener('input', rebuildOptions);

        searchInput.addEventListener('keydown', function (e) {
            var items = optionsEl.querySelectorAll('.dpr-select-option');
            if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
                e.preventDefault();
                if (!items.length) return;
                highlight += (e.key === 'ArrowDown' ? 1 : -1);
                if (highlight < 0) highlight = 0;
                if (highlight > items.length - 1) highlight = items.length - 1;
                for (var i = 0; i < items.length; i++) {
                    items[i].classList.toggle('dpr-select-hl', i === highlight);
                }
                items[highlight].scrollIntoView({ block: 'nearest' });
            } else if (e.key === 'Enter') {
                e.preventDefault();
                var active = optionsEl.querySelector('.dpr-select-hl') || optionsEl.querySelector('.dpr-select-option.selected');
                if (active) choose(active);
            } else if (e.key === 'Escape') {
                e.preventDefault();
                close();
                trigger.focus();
            } else if (e.key === 'Tab') {
                close();
            }
        });

        optionsEl.addEventListener('click', function (e) {
            var item = e.target.closest('.dpr-select-option');
            if (!item || item.classList.contains('disabled')) return;
            choose(item);
        });

        sel.addEventListener('change', function () {
            sync();
            if (panel.classList.contains('dpr-select-panel-open')) rebuildOptions();
        });

        // Mirror state changes done by other scripts (disabled toggles, option
        // lists loaded by AJAX, Bootstrap is-invalid, hidden selects, ...).
        var observer = new MutationObserver(function () {
            if (!sel.isConnected) {
                if (panel.parentNode) panel.parentNode.removeChild(panel);
                if (wrap.parentNode) wrap.parentNode.removeChild(wrap);
                observer.disconnect();
                return;
            }
            sync();
            if (panel.classList.contains('dpr-select-panel-open')) rebuildOptions();
        });
        observer.observe(sel, {
            attributes: true,
            attributeFilter: ['disabled', 'required', 'class', 'style', 'hidden'],
            childList: true,
            subtree: true
        });

        sync();
    }

    function scan(root) {
        var scope = (root && root.querySelectorAll) ? root : document;
        var found = [];
        if (scope.nodeType === 1 && scope.tagName === 'SELECT') found.push(scope);
        scope.querySelectorAll('select').forEach(function (s) { found.push(s); });
        found.forEach(enhance);
    }

    function init() {
        scan(document);

        var scheduled = null;
        var bodyObserver = new MutationObserver(function (mutations) {
            var hasElement = false;
            for (var i = 0; i < mutations.length && !hasElement; i++) {
                var added = mutations[i].addedNodes;
                for (var j = 0; j < added.length; j++) {
                    if (added[j].nodeType === 1) { hasElement = true; break; }
                }
            }
            if (!hasElement || scheduled) return;
            scheduled = setTimeout(function () {
                scheduled = null;
                scan(document);
            }, 60);
        });
        bodyObserver.observe(document.body, { childList: true, subtree: true });
    }

    document.addEventListener('click', function (e) {
        if (!openApi) return;
        if (e.target.closest('.dpr-select-trigger') || e.target.closest('.dpr-select-panel')) return;
        closeOpen();
    });

    window.addEventListener('scroll', function () {
        if (openApi) openApi.reposition();
    }, true);

    window.addEventListener('resize', function () { closeOpen(); });
    document.addEventListener('hidden.bs.modal', closeOpen, true);

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
