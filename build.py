"""Build three deterministic distributions from the portable skill. Python 3.10+."""
from pathlib import Path
import hashlib, io, json, re, zipfile, argparse
ROOT = Path(__file__).resolve().parent
NAME = 'keyshot-ai-shots-prompt-assistant'
SOURCE = ROOT / 'skills' / NAME
FILES = ('SKILL.md', 'LICENSE', 'references/modes.md')

def validate(ok, error):
    if not ok:
        raise ValueError(error)

def generate():
    data = {}
    for path in FILES:
        f = SOURCE / path
        validate(f.resolve().is_relative_to(SOURCE.resolve()) and not f.is_symlink(), path)
        data[path] = f.read_bytes().replace(b'\r\n', b'\n')
    validate(data['LICENSE'] == (ROOT/'LICENSE').read_bytes().replace(b'\r\n',b'\n'), 'license mismatch')
    header, body = data['SKILL.md'].decode().split('---',2)[1:]
    def field(key):
        match = re.search(r'^ *'+key+r': (.+)$',header,re.M)
        validate(match, 'missing '+key)
        return match[1].strip('"')
    version = field('version')
    validate(field('name') == NAME and re.fullmatch(r'\d+\.\d+\.\d+',version), 'identity')
    validate('(references/modes.md)' in body and data['references/modes.md'].strip(), 'reference')
    manifest = dict(name=NAME,version=version,description=field('description'),author={'name':field('author')})
    result = {}
    for kind, entry in [('skill',None),('openai','plugin.json'),('claude-code','.claude-plugin/plugin.json')]:
        prefix = ('skills/' if entry else '') + NAME + '/'
        members = {prefix+p:b for p,b in data.items()}
        if entry:
            if kind == 'claude-code':
                members['LICENSE'] = data['LICENSE']
                members['README.md'] = (f"# KeyShot AI Shots {version}\n\n{field('description')} "
                    "Load this extracted folder with Claude Code using --plugin-dir and ask for a prompt. "
                    "For example, ask to restyle a speaker in satin aluminum under soft window light. "
                    "Paste the resulting text into KeyShot. The plugin requires no credentials or rendering connection.\n").encode()
            m = manifest.copy()
            if kind == 'openai':
                m['$schema'] = 'https://agent-plugins.org/schemas/1.0.0/plugin.schema.json'
            members[entry] = (json.dumps(m,sort_keys=True,indent=2)+'\n').encode()
        buf = io.BytesIO()
        with zipfile.ZipFile(buf,'w') as z:
            for path,b in sorted(members.items()):
                info = zipfile.ZipInfo(path,(2020,1,1,0,0,0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                z.writestr(info,b,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
        with zipfile.ZipFile(buf) as z:
            validate(z.testzip() is None and {p:z.read(p) for p in z.namelist()} == members,kind)
        result[f'{NAME}-{version}-{kind}.zip'] = buf.getvalue()
    result['SHA256SUMS'] = ''.join(f'{hashlib.sha256(b).hexdigest()}  {n}\n' for n,b in sorted(result.items())).encode()
    return result

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--verify',action='store_true')
    args = parser.parse_args()
    outputs = generate()
    dest = ROOT/'dist'
    if not args.verify:
        dest.mkdir(exist_ok=True)
    for name,b in outputs.items():
        f = dest/name
        if not args.verify:
            f.write_bytes(b)
        validate(f.read_bytes()==b, 'Stale output '+name)
    print('Verified three packages and SHA256SUMS.')
