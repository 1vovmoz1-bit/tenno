"""Offline baseline/candidate visual and compositing checks (optional Playwright, Pillow).
Usage: python -B scripts/bench_renderer_layers.py BASE_DIST CANDIDATE_DIST CHROMIUM OUT
All resources are fulfilled from the two builds; no WFM requests or account data.
RGBA is a geometry-derived potential surface size, NOT measured GPU allocation.
Headless shells may omit compositor-layer events; those counts are then null.
"""
import json
import mimetypes
import sys
from pathlib import Path
from urllib.parse import urlparse
from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright

base, candidate, browser_path, out = map(Path, sys.argv[1:])
out.mkdir(parents=True, exist_ok=True)
mocks = """(() => {
  const Now=Date; const fixed=1798531200000;
  window.Date=class extends Now {constructor(...a){super(...(a.length?a:[fixed]));}static now(){return fixed;}};
  const state={connected:false,inventory_count:0,verified:false,cached_inventory:false,catalog_count:0,orders_count:0};
  window.tenno={health:async()=>({}),overlayHotkeyGet:async()=>({ok:true,hotkey:'Control+Shift+O'}),
      onHealth:()=>()=>{},onTrade:()=>()=>{},onNotice:()=>()=>{},onBackend:()=>()=>{},
      call:async(cmd,args)=>({ok:true,data:cmd==='inventory'?{items:[],total:0,priced:0,page:0,state}:cmd==='status'?state:cmd==='world'?{cycles:[],fissures:[]}: {}})
  };
})()"""


def open_page(browser, root, size, reduced):
    page = browser.new_page(viewport=dict(width=size[0], height=size[1]),
                            reduced_motion='reduce' if reduced else 'no-preference')
    page.add_init_script(mocks)

    def serve(route):
        url = urlparse(route.request.url)
        path = (root / ('index.html' if url.path == '/' else url.path.lstrip('/'))).resolve()
        if url.hostname != 'tenno.test' or not path.is_relative_to(root.resolve()) or not path.is_file():
            route.abort()
        else:
            route.fulfill(path=path, content_type=mimetypes.guess_type(path)[0] or 'application/octet-stream')
    page.route('**/*', serve)
    session = page.context.new_cdp_session(page)
    latest = []
    session.on("LayerTree.layerTreeDidChange", lambda data: latest.__setitem__(slice(None), data.get("layers", [])))
    session.send("LayerTree.enable")
    page.goto("http://tenno.test/")
    page.wait_for_selector(".wukong-wind-transition", state='attached')
    return page, latest


def probe_transition(page, reduced):
    result=page.evaluate('''(reduced) => {
      const e=document.querySelector('.wukong-wind-transition');
      const a=e.getAnimations().find(x=>x.animationName==='tenno-cloud-enter');
      if(!a || reduced)return null;
      a.pause();a.currentTime=200;
      const style=getComputedStyle(e);
      const sample={display:style.display,opacity:Number(style.opacity)};
      a.play();return sample;
    }''',reduced)
    if not reduced:
        assert result and result['display']=='block' and result['opacity']>0, result


def inspect_layer(page, layers):
    return page.evaluate("""() => {
      let e=document.querySelector('.wukong-wind-transition');
      let p=getComputedStyle(e), r=e.getBoundingClientRect();
      let inventory=document.querySelector('.inventory-story .ux-page');
      return {display:p.display,opacity:p.opacity,logicalRGBABytes:Math.ceil(r.width)*Math.ceil(r.height)*4,
        arrivalAnimation:p.animationName,residual:inventory?getComputedStyle(inventory,'::after').display:null};
    }""") | {'layers': len(layers) or None, 'drawnLayers': sum(bool(l.get('drawsContent')) for l in layers) if layers else None}


reports = {}
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=str(browser_path), args=[
        '--no-sandbox','--disable-dev-shm-usage','--no-zygote',
        '--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
    try:
        for size in [(1480,890),(1920,1080)]:
            for reduced in [False, True]:
                key=f'{size[0]}-{reduced}'
                reports[key]={}
                for variant, root in [('baseline',base),('candidate',candidate)]:
                    page,layers=open_page(browser,root,size,reduced)
                    entries={}
                    for scene in ['Обзор','Инвентарь','Настройки']:
                        if scene!='Обзор':
                            page.locator('nav').get_by_role('button',name=scene).click()
                        probe_transition(page,reduced)
                        # Wait for the same finite animation (680/740ms) to complete naturally.
                        page.wait_for_timeout(1000)
                        entries[scene]=inspect_layer(page,layers)
                        screenshot=out/f'{variant}-{key}-{scene}.png'
                        page.screenshot(path=screenshot,animations='disabled')
                    reports[key][variant]=entries
                    page.close()
                for scene in ['Обзор','Инвентарь','Настройки']:
                    a=Image.open(out/f'baseline-{key}-{scene}.png').convert('RGB')
                    b=Image.open(out/f'candidate-{key}-{scene}.png').convert('RGB')
                    channels=ImageChops.difference(a,b).split()
                    diff=ImageChops.lighter(ImageChops.lighter(channels[0],channels[1]),channels[2])
                    changed=sum(n for i,n in enumerate(diff.histogram()) if i>0)
                    reports[key].setdefault('pixelDiff',{})[scene]=changed
                    assert changed <= a.width*a.height*0.0001, (key,scene,changed)
                    assert reports[key]['candidate'][scene]['display']=='none', (key,scene,reports[key])
                assert reports[key]['candidate']['Инвентарь']['residual']=='none'
    finally:
        browser.close()
print(json.dumps(reports,ensure_ascii=False,indent=2))
