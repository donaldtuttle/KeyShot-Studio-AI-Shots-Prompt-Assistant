"""Render one reproducible GLB product shot through Export Viewer's own PNG capture."""
import argparse
import json
import math
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

from PIL import Image
from playwright.sync_api import sync_playwright, Error as PlaywrightError
from prepare import APP, DEMO, STUDIO, PACKAGES, REV, verified, digest

DEFAULT = dict(size=[1000,1000], azimuth=32, elevation=20, fov=32, fill=.78,
               rotation=[0,0,0], offset=[0,0,0], distance=None, background='#e5e6e8',
               hdriRotation=0, environment=1, key=.55, showHDR=False, exposure=1.1,
               lights=[], ground='catcher', reflection=.24, roughness=.2, shadow=.35, ao=.6,
               reflectHDR=False, glass='openpbr', tone='aces', samples=0)
SCHEMA = 'export-viewer/1'
BASE = 'https://export-viewer.invalid'
CDN = 'https://cdn.jsdelivr.net/npm/'

def require(ok, message):
    if not ok:
        raise ValueError(message)

def number(n, lo, hi):
    return type(n) in (int, float) and math.isfinite(n) and lo <= n <= hi

def vector(v, k=3, lo=-100, hi=100):
    return isinstance(v,list) and len(v)==k and all(number(i,lo,hi) for i in v)

def color(v):
    return isinstance(v,str) and re.fullmatch(r'#[a-fA-F0-9]{6}', v)

def validate(s):
    require(s.keys() == DEFAULT.keys(), 'Unknown shot keys: '+', '.join(s.keys()-DEFAULT.keys()))
    require(vector(s['size'],2,96,4096) and all(type(n) is int for n in s['size']), 'Invalid size')
    for k,a,b in [('fov',15,100), ('elevation',-89.95,89.95), ('azimuth',-3600,3600),
                  ('fill',.05,1), ('hdriRotation',-3600,3600), ('exposure',.001,100),
                  ('environment',0,100), ('key',0,100), ('reflection',0,1), ('roughness',0,1),
                  ('shadow',0,1), ('ao',0,1)]:
        require(number(s[k],a,b), f'{k} must be in [{a}, {b}]')
    require(vector(s['rotation'],3,-3600,3600) and vector(s['offset']), 'Invalid rotation or offset')
    require(s['distance'] is None or number(s['distance'],.01,1000), 'Invalid camera distance')
    require(color(s['background']), 'Background must be #rrggbb')
    require(s['glass'] in ('openpbr','strict') and s['tone'] in ('aces','agx','neutral'), 'Invalid glass or tone')
    for k in ['showHDR','reflectHDR']:
        require(type(s[k]) is bool, k+' must be a boolean')
    n = s['samples']
    require(type(n) is int and (n==0 or 4<=n<=65536), 'Use 0 for raster or at least 4 samples for path tracing')
    require(s['ground'] in ['off','catcher','only','lit'], 'Invalid ground mode')
    require(s['ground']!='lit' or n, 'Lit floor requires path tracing')
    require(isinstance(s['lights'],list), 'lights must be an array')
    for light in s['lights']:
        require(isinstance(light,dict) and light.keys() <= {'type','position','color','intensity','size'},
                'Invalid light keys')
        kind = light.get('type')
        require(kind in ['area','spot','point','directional'] and vector(light.get('position'))
                and any(light['position']) and color(light.get('color'))
                and number(light.get('intensity'),0,1e6), 'Invalid light definition')
        require(vector(light.get('size'),2,.001,100) if kind=='area' else 'size' not in light,
                'Only area lights take a required [width,height]')

def inspect_model(path):
    with path.open('rb') as f:
        header = f.read(20)
        require(len(header)==20, 'Truncated GLB')
        magic,version,total,size,kind = struct.unpack('<4sIII4s', header)
        require(magic==b'glTF' and version==2 and total==path.stat().st_size and kind==b'JSON'
                and size<=total-20, 'Expected a valid GLB 2.0 file')
        doc = json.loads(f.read(size))
    for entry in doc.get('images',[])+doc.get('buffers',[]):
        require(entry.get('uri','data:').lower().startswith('data:'), 'Please embed all buffers and images in the GLB')
    return doc['asset'].get('generator','unspecified')

def browser_path(runtime, explicit):
    if explicit:
        return str(explicit.resolve())
    if (runtime/'node_modules/@sparticuz/chromium').is_dir():
        temp = runtime/'shell'
        temp.mkdir(exist_ok=True,mode=0o700)
        js = "import chromium from '@sparticuz/chromium';console.log(await chromium.executablePath());"
        return subprocess.check_output(['node','--input-type=module','-e',js],cwd=runtime,
                env={**os.environ,'TMPDIR':str(temp)},text=True).strip()
    return None

def load(page, runtime, model, hdr, errors):
    # Intercept all page requests. The app's two startup URLs are local file slots.
    # Only the pinned code, local resources and these exact assets are visible.
    assets = {
        BASE+'/'+APP+'?mobile=0':(verified(runtime,APP),'text/html; charset=utf-8'),
        BASE+'/'+DEMO:(model,'model/gltf-binary'),
        BASE+'/FlashLight_ENV.hdr':(hdr,'application/octet-stream'),
    }
    modules = runtime/'node_modules'
    prefixes = {}
    for package,version in PACKAGES.items():
        folder = (modules/package).resolve()
        meta = json.loads((folder/'package.json').read_text())
        require(meta['version']==version,'Unexpected package version: '+package)
        prefixes[CDN+package+'@'+version+'/'] = folder
    def intercept(route):
        url = route.request.url
        if url in assets:
            path,mime = assets[url]
            return route.fulfill(path=path,content_type=mime)
        for prefix,folder in prefixes.items():
            if not url.startswith(prefix):
                continue
            file = (folder/urlsplit(url[len(prefix):]).path).resolve()
            if file.is_relative_to(folder) and file.is_file() and file.suffix in ('.js','.wasm'):
                mime = 'application/wasm' if file.suffix=='.wasm' else 'application/javascript'
                return route.fulfill(path=file,content_type=mime,headers={'Access-Control-Allow-Origin':'*'})
        if not url.endswith('/favicon.ico'):
            errors.append('Unresolved request: '+url.split('?')[0][:160])
        return route.abort()
    page.context.route('**/*',intercept)
    page.on('pageerror',lambda exc:errors.append(str(exc)[:500]))
    def log(msg):
        if msg.type=='error' or msg.text.startswith(('Default model not loaded','Screenshot failed','THREE.GLTFLoader: Couldn')):
            errors.append(msg.text[:600])
    page.on('console',log)
    page.add_init_script("localStorage.setItem('gltfViewer.autoDrop','false')")
    page.goto(BASE+'/'+APP+'?mobile=0',wait_until='domcontentloaded')
    page.wait_for_function('() => window.viewer?.models.length===1 && !!viewer.env.equirect')

def run(args, s, model, hdr, tmp):
    runtime = args.runtime.resolve()
    errors = []
    shell = browser_path(runtime,args.browser)
    flags = ['--disable-dev-shm-usage']
    if args.software or (shell and not args.browser):
        flags += ['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=shell, args=flags)
        try:
            w,h = s['size']
            page = b.new_page(viewport={'width':w,'height':h},device_scale_factor=1,
                              accept_downloads=True,service_workers='block')
            page.set_default_timeout(args.timeout*1000)
            load(page,runtime,model,hdr,errors)
            require(not errors,'Viewer failed to load')
            stats = page.evaluate(Path(__file__).with_name('direct.js').read_text(encoding='utf-8'),
                                  dict(s=s,modelName=model.name,hdrName=hdr.name))
            stats['chromium'] = b.version
            if s['samples']:
                page.wait_for_function("""n => {
                    const p = viewer.pt;
                    return p.enabled && !p.loading && !p.sceneDirty && !p.cameraDirty &&
                      !p.tracer.isCompiling && p.tracer.samples >= n;
                }""",arg=s['samples'])
            with page.expect_download() as event:
                result = page.evaluate("""async () => {
                    const v = viewer, p = v.pt;
                    // captureFrame submits the canvas synchronously. Read the count
                    // before asynchronous PNG encoding can add more path samples.
                    const capture = v.saveScreenshot();
                    const samples = p.enabled ? p.tracer.samples : 0;
                    const cam = await capture;
                    if (!cam) throw Error('No screenshot returned by viewer');
                    return {camera:cam,samples,
                            lost:v.renderer.getContext().isContextLost()};
                }""")
            event.value.save_as(tmp)
            require(not errors and not result['lost'],'Rendering failed')
            require(result['samples']>=s['samples'], 'Requested samples were not reached')
            stats['samples'] = result['samples']
            camera = result['camera']
            for key in ('id','name'):
                camera.pop(key,None)
            return camera,stats
        except (PlaywrightError,ValueError) as exc:
            raise ValueError(str(exc)+' '+' | '.join(errors[:4])) from exc
        finally:
            b.close()

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--runtime',required=True,type=Path)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument('--model',type=Path,help='Self-contained GLB')
    src.add_argument('--demo',action='store_true')
    p.add_argument('--hdr',type=Path,help='Local Radiance HDR. Default is the verified 2K studio.')
    p.add_argument('--output',type=Path,required=True,help='New PNG. A matching .json is also created.')
    p.add_argument('--shot',default='{}',help='JSON object of shot parameters or path to one')
    p.add_argument('--replay',type=Path,help='Prior shot record. Apply --shot on top of it.')
    p.add_argument('--browser',type=Path,help='Trusted Chromium executable, overriding runtime or Playwright')
    p.add_argument('--software',action='store_true',help='Use SwiftShader')
    p.add_argument('--timeout',type=int,default=180,help='Seconds per browser wait')
    args = p.parse_args()
    model = args.model or verified(args.runtime,DEMO)
    hdr = args.hdr or verified(args.runtime,STUDIO)
    require(hdr.suffix.lower()=='.hdr' and hdr.is_file(),'Supply a Radiance HDR file')
    generator = inspect_model(model)
    output = args.output
    record = output.with_suffix('.json')
    require(output.suffix.lower()=='.png' and not output.exists() and not record.exists(),'Choose an unused PNG and JSON basename')
    require(args.timeout>0,'Timeout must be positive')
    s = DEFAULT.copy()
    if args.replay:
        prior = json.loads(args.replay.read_text(encoding='utf-8'))
        require(prior['schema']==SCHEMA and prior['viewer']==REV,'Different viewer or shot version')
        require(prior['model']['sha256']==digest(model),'Replay requires the same GLB')
        require(args.hdr or prior['hdr']['sha256']==digest(hdr),'Specify --hdr for the previous HDR or its replacement')
        s.update(prior['settings'])
    changes = json.loads(args.shot if args.shot.lstrip().startswith('{') else Path(args.shot).read_text(encoding='utf-8'))
    require(isinstance(changes,dict),'Expected a shot object')
    s.update(changes)
    validate(s)
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as td:
        tmp = Path(td)/'capture.png'
        camera,stats = run(args,s,model,hdr,tmp)
        with Image.open(tmp) as im:
            require(im.format=='PNG' and list(im.size)==s['size'],'Unexpected screenshot format or dimensions')
            require(any(a!=b for a,b in im.convert('RGB').getextrema()),'Uniform image. Check lighting, material and framing.')
        data = dict(schema=SCHEMA,viewer=REV,settings=s,camera=camera,observed=stats,
                    model=dict(name=model.name,sha256=digest(model),generator=generator),
                    hdr=dict(name=hdr.name,sha256=digest(hdr)),png=dict(name=output.name,sha256=digest(tmp)))
        serialized = json.dumps(data,indent=2,allow_nan=False)+'\n'
        with output.open('xb') as f:
            f.write(tmp.read_bytes())
        with record.open('x',encoding='utf-8') as f:
            f.write(serialized)
    print(json.dumps(dict(png=str(output),shot=str(record),size=s['size'],meshes=stats['meshes'],
                     clipped=stats['clipped'],samples=stats['samples'])))

if __name__=='__main__':
    try:
        main()
    except (ValueError,OSError,PlaywrightError,subprocess.CalledProcessError,KeyError,TypeError,AttributeError) as exc:
        sys.exit(f'Export Viewer: {exc}')
