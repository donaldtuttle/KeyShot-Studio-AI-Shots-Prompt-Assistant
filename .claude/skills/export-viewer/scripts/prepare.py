"""Prepare a private, reusable Export Viewer runtime outside the skill folder."""
import argparse
import hashlib
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

REV = 'b3ffeb27d3f085339c5fd5967f4e0324b6da815d'
APP = 'gltf_viewer.html'
DEMO = 'Locator_OpenPBR.glb'
STUDIO = 'FlashLight_ENV_2K.hdr'
THREE_POINT = 'Studio-Three-Point-4K.hdr'
CHECKS = {
    APP: 'faed86c1ca1df829d6cdbc5e38075e10d8057ed87875cfe1700a7535b0534ddd',
    DEMO: '5fdc21c7593071f319b6bc6c4cb34ed2a111ade823f5d05474bc731705416d3a',
    STUDIO: 'ed54d3351db1352796740dc4664196e37040d53b4042267267301ab88710e501',
    THREE_POINT: '208076e1523c24d8fb73e7e115f086436f53caeebca921c611df89de4c357018',
}
PACKAGES = {'three':'0.187.0', 'three-mesh-bvh':'0.9.18',
            'three-gpu-pathtracer':'0.0.28', '@dimforge/rapier3d-compat':'0.14.0'}

def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()

def verified(folder, name):
    f = folder / name
    if not f.is_file() or digest(f) != CHECKS[name]:
        raise ValueError(f'Need the verified {name}. Prepare a fresh runtime.')
    return f

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('runtime', type=Path, help='New private directory for viewer and dependencies')
    p.add_argument('--zip', type=Path, help='Use a matching Export Viewer source ZIP instead of GitHub')
    p.add_argument('--demo', action='store_true', help='Include Locator, exclusively for use in Export Viewer')
    p.add_argument('--three-point', action='store_true', help='Include the 4K three-point HDR')
    p.add_argument('--linux-shell', action='store_true', help='Install a headless Chromium with software WebGL on Linux x64')
    args = p.parse_args()
    root = args.runtime.resolve()
    if root.exists() and any(root.iterdir()):
        raise ValueError('Choose a new empty runtime directory.')
    root.mkdir(parents=True, exist_ok=True)
    names = [APP, STUDIO] + ([DEMO] if args.demo else []) + ([THREE_POINT] if args.three_point else [])
    for name in names:
        if args.zip:
            with zipfile.ZipFile(args.zip) as z:
                matches = [s for s in z.namelist() if s.split('/')[-1] == name]
                if len(matches) != 1 or z.getinfo(matches[0]).file_size > 16_000_000:
                    raise ValueError('Missing or ambiguous viewer asset: '+name)
                data = z.read(matches[0])
        else:
            url = f'https://raw.githubusercontent.com/donaldtuttle/Export-Viewer-Web/{REV}/{name}'
            with urllib.request.urlopen(url, timeout=60) as response:
                data = response.read(16_000_001)
        if hashlib.sha256(data).hexdigest() != CHECKS[name]:
            raise ValueError(f'Unexpected bytes for {name}. Use matching source ZIP or refresh the integration.')
        (root/name).write_bytes(data)
        print(f'Verified {name}', flush=True)
    npm = shutil.which('npm')
    if not npm:
        raise ValueError('Node.js and npm are required for setup.')
    packages = [f'{key}@{version}' for key, version in PACKAGES.items()]
    if args.linux_shell:
        packages.append('@sparticuz/chromium@149.0.0')
    (root/'package.json').write_text('{"name":"export-viewer-local","private":true}\n')
    subprocess.run([npm, 'install','--save-exact','--ignore-scripts','--no-audit','--no-fund',
                    '--fetch-retries=2', *packages],cwd=root, check=True)
    print('Ready:', root)

if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError, zipfile.BadZipFile) as exc:
        sys.exit(f'Export Viewer setup failed: {exc}')
