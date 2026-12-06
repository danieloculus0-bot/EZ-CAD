"""Targeted beta regression, against the installed runtime URL."""
import sys
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={'width':1440,'height':900})
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(sys.argv[1])
    assert page.evaluate("typeof window.ezcadDecodeSpaceMouseReport === 'function'"), ('Packaged viewport script missing', errors)
    page.evaluate("model.units='mm'")
    page.locator('[data-cad-tab=all]').click()
    def ready():
        page.wait_for_function("document.querySelector('#status').textContent==='Geometry regenerated'")
    page.locator('[data-tool=rectangle]').click()
    page.locator('#f_w').fill('40')
    page.locator('#f_h').fill('20')
    page.locator('#apply').click()
    ready()
    assert page.evaluate("Object.values(mesh.sketch_edges)[0].profile.length") == 4
    def green():
        return page.evaluate("""() => {
          const p=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
          let n=0;for(let i=0;i<p.length;i+=4)if(p[i]>130&&p[i+1]>200&&p[i+2]<155&&p[i+1]>p[i]+20)n++;
          return n
        }""")
    assert green()>30, 'Committed sketch was not drawn in the viewport'
    def wait_preview():
        page.wait_for_function("""() => {
          const s=document.querySelector('#extrusion_preview_note')?.textContent||'';
          return s==='Live geometry preview'||s.startsWith('Preview: ');
        }""")
        note=page.locator('#extrusion_preview_note').text_content()
        assert note=='Live geometry preview', (note,errors)
    original=page.evaluate('JSON.stringify(model)')
    page.locator('[data-feature=extrude]').click()
    wait_preview()
    assert green()>30, 'Extrusion source sketch disappeared'
    assert page.evaluate('JSON.stringify(model)')==original
    assert page.evaluate('mesh.triangles.length')==0
    page.locator('#f_distance').fill('15')
    wait_preview()
    page.locator('#cancel').click()
    assert page.evaluate('JSON.stringify(model)')==original
    assert green()>30
    page.locator('[data-feature=extrude]').click()
    page.locator('#f_distance').fill('15')
    page.locator('#apply').click()
    ready()
    assert abs(page.evaluate('mesh.properties.volume')-12000)<1e-6
    canvas=page.locator('#canvas').bounding_box()
    x=canvas['x']+canvas['width']*.5;y=canvas['y']+canvas['height']*.5
    page.evaluate("setView('front');lastMiddle=0")
    page.mouse.move(x,y)
    page.keyboard.down('Shift')
    page.mouse.down(button='middle')
    page.mouse.move(x+30,y,steps=3)
    page.mouse.up(button='middle')
    page.keyboard.up('Shift')
    assert page.evaluate('basis()[2][0]')<0, 'Right orbit direction incorrect'
    page.evaluate("setView('front');lastMiddle=0")
    page.mouse.move(x,y)
    page.keyboard.down('Shift')
    page.mouse.down(button='middle')
    page.mouse.move(x,y+30,steps=3)
    page.mouse.up(button='middle')
    page.keyboard.up('Shift')
    assert page.evaluate('basis()[2][2]')>0, 'Downward orbit direction incorrect'
    assert page.evaluate("""() => {
      setView('front');
      orbitCamera(0,Math.PI,0);
      if(basis()[2][1]<.999999)return false;
      orbitCamera(0,Math.PI,0);
      if(basis()[2][1]>-.999999)return false;
      for(let i=0;i<500;i++)orbitCamera(.021,-.017,.009);
      const b=basis(),eps=1e-9;
      return b.every(v=>Math.abs(Math.hypot(...v)-1)<eps)
        && Math.abs(dot(b[0],b[1]))<eps&&Math.abs(dot(b[1],b[2]))<eps
        && Math.abs(dot(b[2],b[0]))<eps;
    }"""), 'Camera cannot pass poles or preserve orthonormal frame'
    assert page.evaluate("""() => {
      const reset=()=>{setView('front');view.px=0;view.py=0;view.zoom=1;};
      const motion=(i)=>{reset();const v=[0,0,0,0,0,0];v[i]=100;ezcadApplySpaceMouseMotion(v,1);return basis()};
      motion(0);if(!(view.px>0&&view.py===0&&view.zoom===1))return false;
      motion(1);if(!(view.zoom>1&&view.px===0&&view.py===0))return false;
      motion(2);if(!(view.py>0&&view.zoom===1&&view.px===0))return false;
      if(motion(3)[2][2]<=0)return false;
      if(motion(4)[0][2]>=0)return false;
      if(motion(5)[2][0]<=0)return false;
      reset();ezcadApplySpaceMouseMotion([100,100,100,100,100,100],1);
      return view.px>0&&view.py>0&&view.zoom>1&&basis()[2][2]>0&&basis()[2][0]>0;
    }"""), 'Independent object-mode HID mapping failed'
    assert page.evaluate("""() => {
      const a=new DataView(new ArrayBuffer(12)),b=new DataView(new ArrayBuffer(6));
      for(let i=0;i<6;i++)a.setInt16(i*2,i-3,true);
      for(let i=0;i<3;i++)b.setInt16(i*2,i+1,true);
      return JSON.stringify(ezcadDecodeSpaceMouseReport(1,a).values)===JSON.stringify([-3,-2,-1,0,1,2])
        && ezcadDecodeSpaceMouseReport(2,b).offset===3
        && JSON.stringify(ezcadDecodeSpaceMouseReport(1,b).values)==='[1,2,3]';
    }""")
    assert not errors,errors
    browser.close()
print('PASS: installed sketch visibility, transient preview, exact extrusion, drag orbit, HID packet decoding')
