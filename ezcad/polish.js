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
window.addEventListener('keydown', e => {
    if (e.key !== 'Delete' || e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || e.repeat) return;
    if (typing(e.target) || draft || !selected || document.getElementById('ez-drawing-editor')) return;
    const f = model.features.find(x => x.id === selected), button = document.getElementById('delete');
    if (!f || !button) return;
    e.preventDefault();
    const deps = dependents(f.id).map(x => x.name || x.type);
    const params = Object.entries(model.parameters || {}).filter(([, row]) => row?.feature === f.id).map(([name]) => name);
    let msg = 'Delete "' + (f.name || f.type) + '"?';
    if (deps.length) msg += '\n\nThese features depend on it and will fail to regenerate:\n  ' + deps.join('\n  ');
    if (params.length) msg += '\n\nNamed dimensions removed with it: ' + params.join(', ') + '. Equations that use them will fail.';
    if (deps.length || params.length) msg += '\n\nThe delete is rejected if the model cannot regenerate.';
    if (confirm(msg)) button.click();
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

/* ---------- Hole form: show only the inputs the chosen start/termination use ---------- */
function syncHoleFields() {
    if (draft?.type !== 'hole' || !document.getElementById('f_start')) return;
    const show = (id, visible) => { const el = document.getElementById(id)?.closest('.field'); if (el) el.hidden = !visible; };
    const start = document.getElementById('f_start').value, extent = document.getElementById('f_extent').value;
    show('f_offset', start === 'plane');
    show('f_depth', extent === 'distance');
    for (const id of ['f_start', 'f_extent']) document.getElementById(id).addEventListener('change', syncHoleFields);
}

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
