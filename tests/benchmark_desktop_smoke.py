"""Benchmark F: multiple documents, tab switching, per-document undo, close prompts, recent files."""
import sys, tempfile
from pathlib import Path
import os
sys.path.insert(0, os.path.dirname(__file__))
from gui_harness import app
IN=25.4
with app(port=18814,width=1440,height=900) as page:
    box=page.locator('#canvas').bounding_box()
    dialogs=[]
    def on_dialog(d):
        dialogs.append((d.type,d.message))
        d.accept(answers.pop(0) if answers else d.default_value) if d.type=='prompt' else (d.dismiss() if dismiss_confirm[0] else d.accept())
    answers=[];dismiss_confirm=[False]
    page.on('dialog',on_dialog)
    def ready(): page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'",timeout=30000)
    def cs(p): x,y=page.evaluate('(p)=>sketchProject(p)',p); page.mouse.click(box['x']+x,box['y']+y)
    def block(w):
        page.locator('#new_sketch').click(); page.locator('[data-plane="XY"]').click(); page.locator('[data-profile="rectangle"]').click()
        cs([-10,-10]); cs([10,10]); page.locator('#f_w').fill(str(w)); page.locator('#f_h').fill('1'); page.locator('#f_w').dispatch_event('input')
        page.locator('#finish_sketch').click(); ready()
        page.locator('[data-feature="extrude"]').click(); page.locator('#f_distance').fill('1'); page.locator('#apply').click(); ready()
    tabs=lambda: page.locator('#ez_document_tabs [role="tab"]')
    vol=lambda: page.evaluate('mesh.properties?.volume||0')
    block(2); answers.append('alpha')
    with page.expect_download() as d: page.keyboard.press('Control+s')
    a_path=Path(tempfile.mkdtemp())/'alpha.ezpt'; d.value.save_as(a_path)
    assert page.locator('#ez_doc_dirty').is_hidden()
    # New document in a second tab (Ctrl+N keeps alpha open in its own tab).
    page.keyboard.press('Control+n'); page.wait_for_timeout(800)
    n_tabs=tabs().count()
    block(3)
    assert page.locator('#ez_doc_dirty').is_visible(), 'unsaved indicator'
    # Switch back: alpha geometry and its own undo history.
    tabs().first.click(); page.wait_for_timeout(600)
    assert abs(vol()-2*IN**3)<1e-6, vol()
    a_hist=page.evaluate('history.length')
    tabs().last.click(); page.wait_for_timeout(600)
    assert abs(vol()-3*IN**3)<1e-6
    page.keyboard.press('Control+z'); ready(); page.keyboard.press('Control+z'); page.wait_for_timeout(800)
    assert page.evaluate('model.features.length')==0
    page.keyboard.press('Control+y'); ready()
    tabs().first.click(); page.wait_for_timeout(600)
    assert page.evaluate('history.length')==a_hist and abs(vol()-2*IN**3)<1e-6, 'undo in tab 2 leaked into tab 1'
    # Close the dirty second tab: confirmation, cancel keeps it.
    tabs().last.click(); page.wait_for_timeout(400)
    dismiss_confirm[0]=True; page.keyboard.press('Control+w'); page.wait_for_timeout(400)
    assert tabs().count()==n_tabs, 'cancel close kept tab'
    dismiss_confirm[0]=False; page.keyboard.press('Control+w'); page.wait_for_timeout(800)
    assert tabs().count()==n_tabs-1
    assert any(t=='confirm' for t,_ in dialogs), dialogs
    # Recent documents reopen alpha.
    page.locator('#ez_menu_file').click(); recent=page.locator('#ez_recent_0')
    assert recent.inner_text().startswith('Recent: alpha.ezpt'), recent.inner_text()
    page.keyboard.press('Escape')
    # Views: standard views and fit keep geometry framed.
    for v in ('front','top','right','iso'):
        page.locator(f'[data-view="{v}"]').click()
    page.locator('#fit').click()
    framed=page.evaluate("(()=>{const b=mesh.properties.bounds;const p=project(mesh.properties.center);return p[0]>0&&p[0]<W()&&p[1]>0&&p[1]<H()})()")
    assert framed
    assert not page.errors, page.errors
    print('PASS: Benchmark F tabs, per-document undo, unsaved indicator, close confirm/cancel, recent files, views', n_tabs)
