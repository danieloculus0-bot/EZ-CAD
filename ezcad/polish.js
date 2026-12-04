/* Usability polish for the part workspace.
 *
 * - Live document-unit indicator that switches between inches and millimetres
 *   without changing geometry (undoable; refused if any equation would change).
 * - Delete key removes the selected feature after confirmation, naming any
 *   dependent features that would fail.
 * - Downloads use the document name instead of a generic "part" prefix.
 *
 * Loaded after the other workspace scripts. Relies on the shared globals
 * declared by index.html (model, draft, selected, commit, renderForm, ...).
 */
(() => {
'use strict';
const UNIT_NAMES = {in: 'inches', mm: 'millimetres'};

/* ---------- Document units ---------- */
const badge = document.querySelector('.panel.right .panelhead .badge');
let unitButton = null;
if (badge) {
    unitButton = document.createElement('button');
    unitButton.id = 'units_toggle';
    unitButton.type = 'button';
    unitButton.className = 'badge units-toggle';
    unitButton.setAttribute('aria-label', 'Document units');
    badge.replaceWith(unitButton);
    const style = document.createElement('style');
    style.textContent = '.units-toggle{cursor:pointer;font:inherit;font-size:10px;letter-spacing:.06em}'
        + '.units-toggle:hover{filter:brightness(1.25)}.units-toggle:disabled{opacity:.55;cursor:default}';
    document.head.append(style);
    unitButton.onclick = () => setUnits(lengthUnit() === 'in' ? 'mm' : 'in');
}
function syncUnits() {
    if (!unitButton) return;
    const u = lengthUnit();
    unitButton.textContent = u.toUpperCase();
    unitButton.disabled = !!draft;
    unitButton.title = 'Document units: ' + UNIT_NAMES[u] + '. Click to switch to '
        + UNIT_NAMES[u === 'in' ? 'mm' : 'in'] + '. Geometry is not changed.'
        + (draft ? ' Apply or cancel the current edit first.' : '');
}
async function resolvedMillimetres(doc) {
    if (!doc.parameters || !Object.keys(doc.parameters).length) return {};
    const r = await fetch('/api/parameters', {method: 'POST',
        headers: {'Content-Type': 'application/json'}, body: JSON.stringify({model: doc})});
    if (!r.ok) throw Error((await r.json()).error);
    const values = await r.json(), out = {};
    for (const [name, v] of Object.entries(values)) out[name] = v.mm;
    return out;
}
async function setUnits(unit) {
    if (!(unit in UNIT_NAMES) || unit === lengthUnit()) return;
    if (draft) { status('Apply or cancel the current edit before changing document units', true); return; }
    const next = copy(model);
    next.units = unit;
    try {
        // Equations evaluate bare numbers in document units. Refuse a switch
        // that would silently resize the model rather than reinterpret it.
        const [before, after] = await Promise.all([resolvedMillimetres(model), resolvedMillimetres(next)]);
        const changed = Object.keys(before).filter(k => !(k in after)
            || Math.abs(before[k] - after[k]) > 1e-9 * Math.max(1, Math.abs(before[k])));
        if (changed.length) {
            status('Units not changed: equations for ' + changed.slice(0, 4).join(', ')
                + (changed.length > 4 ? '…' : '') + ' contain unitless lengths. Add explicit units (for example "0.5 in") first.', true);
            return;
        }
    } catch (e) { status(e.message, true); return; }
    if (await commit(next, selected)) status('Document units: ' + UNIT_NAMES[unit] + '. Geometry unchanged.');
}
window.ezSetUnits = setUnits;

/* ---------- Delete key ---------- */
const REF_KEYS = ['sketch', 'source', 'path_id', 'parent', 'panel', 'sketch_id', 'target', 'profile'];
function dependents(id) {
    return model.features.filter(f => f.id !== id && (REF_KEYS.some(k => f[k] === id)
        || (Array.isArray(f.sections) && f.sections.includes(id))));
}
function typing(target) {
    return !!target?.closest?.('input,textarea,select,[contenteditable=""],[contenteditable=true]');
}
function deleteSelected() {
    const f = model.features.find(x => x.id === selected), button = document.getElementById('delete');
    if (draft || !f || !button) return false;
    const deps = dependents(f.id).map(x => x.name || x.type);
    const params = Object.entries(model.parameters || {}).filter(([, row]) => row?.feature === f.id).map(([name]) => name);
    let msg = 'Delete "' + (f.name || f.type) + '"?';
    if (deps.length) msg += '\n\nThese features depend on it and will fail to regenerate:\n  ' + deps.join('\n  ');
    if (params.length) msg += '\n\nNamed dimensions removed with it: ' + params.join(', ') + '. Equations that use them will fail.';
    if (deps.length || params.length) msg += '\n\nThe delete is rejected if the model cannot regenerate.';
    if (confirm(msg)) button.click();
    return true;
}
window.ezDeleteSelected = deleteSelected;
window.addEventListener('keydown', e => {
    if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || e.repeat) return;
    if (document.getElementById('ez-drawing-editor')) return;
    // Escape cancels the active command even while a Properties field has focus.
    if (e.key === 'Escape' && draft && typing(e.target) && e.target.closest('#form')) {
        e.preventDefault();
        e.target.blur();
        const cancelButton = document.getElementById('ez_props_cancel') || document.getElementById('cancel');
        if (cancelButton && !cancelButton.disabled) cancelButton.click(); else cancel();
        return;
    }
    if (e.key !== 'Delete' || typing(e.target) || draft || !selected) return;
    if (deleteSelected()) e.preventDefault();
});

/* ---------- Named downloads ---------- */
const baseDownload = download;
download = function (blob, name) {
    const doc = String(typeof documentName === 'string' ? documentName : '')
        .replace(/\.(ezcad|json)$/i, '').replace(/[^\w.-]+/g, '_').replace(/^[._]+|[._]+$/g, '').slice(0, 80);
    if (doc && doc !== 'Untitled_part') {
        if (/^part\.[a-z0-9]+$/i.test(name)) name = doc + name.slice(4);
        else if (/^(flat-pattern(-bends)?\.dxf|drawing-a3\.svg)$/i.test(name)) name = doc + '-' + name;
    }
    return baseDownload(blob, name);
};

/* ---------- Hole form: thread picker, and only the inputs that apply ---------- */
let threadCatalog = null, clearanceCatalog = null, headCatalog = null;
const standardsLoaded = fetch('/api/hole-standards').then(r => r.ok ? r.json() : {}).catch(() => ({}))
    .then(d => { threadCatalog = d.threads || []; clearanceCatalog = d.clearance || []; headCatalog = d.heads || [];
                 if (draft?.type === 'hole') syncHoleFields(); });
const HOLE_FIELDS = {
    plain: ['f_clearance'], tapped: ['f_thread', 'f_major_diameter', 'f_pitch'],
    counterbore: ['f_screw_head', 'f_clearance', 'f_head_diameter', 'f_head_depth'],
    countersink: ['f_screw_head', 'f_clearance', 'f_head_diameter', 'f_included_angle'],
};
const KIND_ONLY = ['f_screw_head', 'f_clearance', 'f_thread', 'f_major_diameter', 'f_pitch', 'f_head_diameter', 'f_head_depth', 'f_included_angle'];
const byId = id => document.getElementById(id);
const fieldOf = id => byId(id)?.closest('.field');
const near = (a, b) => Math.abs(a - b) <= 1e-6 * Math.max(1, Math.abs(b));
function matchingThread() {
    if (!threadCatalog) return null;
    const major = parseLength(byId('f_major_diameter')?.value), pitch = parseLength(byId('f_pitch')?.value);
    return threadCatalog.find(t => near(t.major_mm, major) && near(t.pitch_mm, pitch)) || null;
}
function setLength(id, mm) {
    const el = byId(id);
    if (el) el.value = String(Number(displayLength(mm).toPrecision(8)));
}
function applyThread(t) {
    setLength('f_major_diameter', t.major_mm);
    setLength('f_pitch', t.pitch_mm);
    setLength('f_diameter', t.tap_mm);
    formValues();
}
function ensureThreadPicker() {
    if (byId('f_thread') || !threadCatalog?.length || !fieldOf('f_major_diameter')) return;
    const wrap = document.createElement('div');
    wrap.className = 'field';
    const label = document.createElement('label');
    label.htmlFor = 'f_thread';
    label.textContent = 'Thread size';
    const pick = document.createElement('select');
    pick.id = 'f_thread';
    pick.append(new Option('Custom (enter major diameter and pitch)', ''));
    for (const [system, title] of [['unified', 'Unified inch (UNC / UNF)'], ['metric', 'ISO metric coarse']]) {
        const group = document.createElement('optgroup');
        group.label = title;
        for (const t of threadCatalog.filter(x => x.system === system)) group.append(new Option(t.label, t.id));
        pick.append(group);
    }
    pick.addEventListener('change', () => {
        const t = threadCatalog.find(x => x.id === pick.value);
        if (t) applyThread(t);
        syncHoleFields();
    });
    wrap.append(label, pick);
    // Typing a custom size deselects the standard entry.
    for (const id of ['f_major_diameter', 'f_pitch']) byId(id).addEventListener('input', () => { pick.value = matchingThread()?.id || ''; });
    (fieldOf('f_hole_kind') || fieldOf('f_major_diameter')).after(wrap);
}
function matchingClearance() {
    if (!clearanceCatalog) return null;
    const d = parseLength(byId('f_diameter')?.value);
    // Prefer the document's own system when a size appears in both tables.
    const system = lengthUnit() === 'mm' ? 'metric' : 'inch';
    const hits = clearanceCatalog.filter(c => near(c.diameter_mm, d));
    return hits.find(c => c.system === system) || hits[0] || null;
}
function ensureClearancePicker() {
    if (byId('f_clearance') || !clearanceCatalog?.length || !fieldOf('f_diameter')) return;
    const wrap = document.createElement('div');
    wrap.className = 'field';
    const label = document.createElement('label');
    label.htmlFor = 'f_clearance';
    label.textContent = 'Fastener clearance';
    const pick = document.createElement('select');
    pick.id = 'f_clearance';
    pick.append(new Option('Custom diameter', ''));
    const metricFirst = lengthUnit() === 'mm';
    const groups = [['inch', 'Inch screws (ASME B18.2.8)'], ['metric', 'Metric screws (ISO 273)']];
    for (const [system, title] of metricFirst ? groups.reverse() : groups) {
        const group = document.createElement('optgroup');
        group.label = title;
        for (const c of clearanceCatalog.filter(x => x.system === system)) group.append(new Option(c.label, c.id));
        pick.append(group);
    }
    pick.addEventListener('change', () => {
        const c = clearanceCatalog.find(x => x.id === pick.value);
        if (c) { setLength('f_diameter', c.diameter_mm); formValues(); }
    });
    wrap.append(label, pick);
    byId('f_diameter').addEventListener('input', () => { pick.value = matchingClearance()?.id || ''; });
    (fieldOf('f_screw_head') || fieldOf('f_hole_kind') || fieldOf('f_diameter')).after(wrap);
}
function matchingHead(kind) {
    if (!headCatalog) return null;
    const hd = parseLength(byId('f_head_diameter')?.value);
    return headCatalog.find(h => h.kind === kind && near(h.head_diameter_mm, hd) && (kind === 'counterbore'
        ? near(h.head_depth_mm, parseLength(byId('f_head_depth')?.value))
        : near(h.included_angle, Number(byId('f_included_angle')?.value)))) || null;
}
function ensureHeadPicker(kind) {
    let pick = byId('f_screw_head');
    if (pick?.dataset.kind === kind) return;
    if (!headCatalog?.length || !fieldOf('f_head_diameter')) return;
    if (pick) pick.closest('.field').remove();
    const wrap = document.createElement('div');
    wrap.className = 'field';
    const label = document.createElement('label');
    label.htmlFor = 'f_screw_head';
    label.textContent = kind === 'counterbore' ? 'Socket head cap screw' : 'Flat head cap screw';
    pick = document.createElement('select');
    pick.id = 'f_screw_head';
    pick.dataset.kind = kind;
    pick.append(new Option('Custom head dimensions', ''));
    const groups = [['inch', 'Inch (ASME B18.3)'], ['metric', kind === 'counterbore' ? 'Metric (ISO 4762)' : 'Metric (ISO 10642)']];
    for (const [system, title] of lengthUnit() === 'mm' ? groups.reverse() : groups) {
        const group = document.createElement('optgroup');
        group.label = title;
        for (const h of headCatalog.filter(x => x.kind === kind && x.system === system)) group.append(new Option(h.label, h.id));
        pick.append(group);
    }
    pick.addEventListener('change', () => {
        const h = headCatalog.find(x => x.id === pick.value);
        if (!h) return;
        setLength('f_head_diameter', h.head_diameter_mm);
        if (h.kind === 'counterbore') setLength('f_head_depth', h.head_depth_mm);
        else if (byId('f_included_angle')) byId('f_included_angle').value = String(h.included_angle);
        if (h.drill_mm != null) setLength('f_diameter', h.drill_mm);
        formValues();
        const clearance = byId('f_clearance');
        if (clearance) clearance.value = matchingClearance()?.id || '';
    });
    for (const id of ['f_head_diameter', 'f_head_depth', 'f_included_angle'])
        byId(id)?.addEventListener('input', () => { pick.value = matchingHead(pick.dataset.kind)?.id || ''; });
    wrap.append(label, pick);
    (fieldOf('f_hole_kind') || fieldOf('f_head_diameter')).after(wrap);
}
function syncHoleFields() {
    if (draft?.type !== 'hole' || !byId('f_start')) return;
    const show = (id, visible) => { const el = fieldOf(id); if (el) el.hidden = !visible; };
    show('f_offset', byId('f_start').value === 'plane');
    show('f_depth', byId('f_extent').value === 'distance');
    const kindSelect = byId('f_hole_kind'), kind = kindSelect?.value || 'plain';
    // Remember the type the form opened with: an existing tapped hole keeps
    // its (possibly custom) thread; only a switch to Tapped gets a default.
    if (kindSelect && !kindSelect.dataset.initialKind) kindSelect.dataset.initialKind = kind;
    if (kind === 'tapped') {
        ensureThreadPicker();
        const pick = byId('f_thread');
        if (pick) {
            const t = matchingThread();
            if (!t && kindSelect.dataset.initialKind !== 'tapped' && !pick.dataset.defaulted) {
                const fallback = threadCatalog.find(x => x.id === (lengthUnit() === 'mm' ? 'M6x1' : '1/4-20 UNC'));
                if (fallback) {
                    kindSelect.dataset.drillBeforeTap = byId('f_diameter')?.value ?? '';
                    applyThread(fallback); pick.value = fallback.id;
                    kindSelect.dataset.autoTapDrill = byId('f_diameter')?.value ?? '';
                }
            } else pick.value = t?.id || '';
            pick.dataset.defaulted = '1';
        }
    }
    // Leaving Tapped restores the drill size the user had, unless they have
    // since typed a different one: the tap drill belonged to the thread.
    if (kind !== 'tapped' && kindSelect?.dataset.autoTapDrill !== undefined) {
        const drillInput = byId('f_diameter');
        if (drillInput && drillInput.value === kindSelect.dataset.autoTapDrill && kindSelect.dataset.drillBeforeTap) {
            drillInput.value = kindSelect.dataset.drillBeforeTap;
            formValues();
        }
        delete kindSelect.dataset.autoTapDrill;
        delete kindSelect.dataset.drillBeforeTap;
        const pick = byId('f_thread');
        if (pick) delete pick.dataset.defaulted;
    }
    if (kind === 'counterbore' || kind === 'countersink') {
        ensureHeadPicker(kind);
        const pick = byId('f_screw_head');
        if (pick) pick.value = matchingHead(kind)?.id || '';
    }
    if (kind !== 'tapped') {
        ensureClearancePicker();
        const pick = byId('f_clearance');
        if (pick) pick.value = matchingClearance()?.id || '';
    }
    for (const id of KIND_ONLY) show(id, (HOLE_FIELDS[kind] || []).includes(id));
    const drill = fieldOf('f_diameter')?.querySelector('label');
    if (drill) drill.textContent = drill.textContent.replace(/^(Tap drill|Drill) diameter/, kind === 'tapped' ? 'Tap drill diameter' : 'Drill diameter');
    for (const el of [byId('f_start'), byId('f_extent'), kindSelect]) {
        if (el && !el.dataset.holeSync) { el.dataset.holeSync = '1'; el.addEventListener('change', syncHoleFields); }
    }
}
window.ezHoleStandardsLoaded = standardsLoaded;

/* ---------- Hole callout readout for the selected hole ---------- */
function holeCallout() {
    if (draft || !selected || mode !== 'model') return;
    const f = model.features.find(x => x.id === selected);
    if (f?.type !== 'hole') return;
    const row = (mesh.hole_callouts || []).find(r => r.feature_id === f.id);
    const form = document.getElementById('form');
    if (!row || !form || document.getElementById('hole_callout')) return;
    const box = document.createElement('div');
    box.id = 'hole_callout';
    box.className = 'hole-callout';
    const label = document.createElement('div');
    label.className = 'tag';
    label.textContent = 'HOLE CALLOUT';
    box.append(label);
    if (row.error) {
        const p = document.createElement('p');
        p.className = 'err';
        p.textContent = row.error;
        box.append(p);
    } else {
        for (const line of row.lines) {
            const code = document.createElement('code');
            code.textContent = line;
            box.append(code);
        }
        for (const note of row.notes) {
            const p = document.createElement('p');
            p.className = 'hole-callout-note';
            p.textContent = note;
            box.append(p);
        }
        const copyButton = document.createElement('button');
        copyButton.id = 'copy_callout';
        copyButton.type = 'button';
        copyButton.textContent = 'Copy callout';
        copyButton.onclick = async () => {
            try { await navigator.clipboard.writeText(row.lines.join('\n')); status('Hole callout copied'); }
            catch { status('Clipboard unavailable; select the callout text to copy it', true); }
        };
        box.append(copyButton);
    }
    form.append(box);
}
{
    const style = document.createElement('style');
    style.textContent = '.hole-callout{margin-top:14px;padding:10px 12px;border:1px solid #394f32;border-radius:6px;background:#1b231c}'
        + '.hole-callout code{display:block;font:13px/1.5 ui-monospace,monospace;color:#e8f2df;user-select:all;margin:4px 0}'
        + '.hole-callout-note{font-size:12px;color:#f4c77a;margin:6px 0}.hole-callout button{margin-top:6px}';
    document.head.append(style);
}

/* ---------- Keep indicators current ---------- */
const baseRender = renderForm;
renderForm = function (...args) { const r = baseRender.apply(this, args); syncUnits(); syncHoleFields(); holeCallout(); return r; };
syncUnits();
})();
