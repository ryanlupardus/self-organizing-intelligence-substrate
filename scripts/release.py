"""Build or verify the versioned publication evidence sidecar."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
import json
from pathlib import Path, PurePosixPath
import re
import zipfile

ROOT = Path(__file__).resolve().parents[1]
RECEIPT = ROOT / 'data/evidence-release.json'
VERSION = 'v1.0.0-research'
MANIFEST = 'SOIS-EVIDENCE-SHA256.json'
EVIDENCE = re.compile(r'^(?:evidence|evidence-012|evidence-replication|exp0(?:0[2-9]|1[01])-evidence)$')


def digest(path):
    with path.open('rb') as handle:
        return file_digest(handle, 'sha256').hexdigest()


def build(dst):
    if dst.exists():
        raise ValueError('Choose a new sidecar destination.')
    files = {file.relative_to(ROOT).as_posix(): file for folder in ROOT.iterdir()
             if folder.is_dir() and EVIDENCE.fullmatch(folder.name)
             for file in folder.rglob('*') if file.is_file()}
    hashes = {name:digest(path) for name,path in sorted(files.items())}
    sizes = sum(path.stat().st_size for path in files.values())
    manifest = json.dumps(hashes,sort_keys=True,separators=(',',':')).encode() + b'\n'
    with zipfile.ZipFile(dst, 'x', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name in [MANIFEST,*hashes]:
            entry = zipfile.ZipInfo(name,date_time=(1980,1,1,0,0,0))
            entry.external_attr = 0o100644 << 16
            entry.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(entry, manifest if name==MANIFEST else files[name].read_bytes(), compresslevel=6)
    record = {'version':VERSION,'name':dst.name,'sha256':digest(dst),'manifest_sha256':sha256(manifest).hexdigest(),
              'files':len(files),'unpacked_bytes':sizes,'zip_bytes':dst.stat().st_size}
    RECEIPT.write_text(json.dumps(record,indent=2)+'\n',encoding='utf-8')
    print(f"Packed {record['files']} files ({record['zip_bytes']:,} bytes compressed).")


def safe_name(name):
    parts = PurePosixPath(name).parts
    return bool(parts and EVIDENCE.fullmatch(parts[0]) and len(parts)>1 and PurePosixPath(name).as_posix()==name
                and not any(p in {'.','..'} or '\\' in p or ':' in p for p in parts))


def verify(src, extract=False):
    trusted = json.loads(RECEIPT.read_bytes())
    if trusted['version'] != VERSION or digest(src) != trusted['sha256']:
        raise ValueError('Sidecar SHA-256 differs from the versioned release receipt.')
    with zipfile.ZipFile(src) as archive:
        manifest = archive.read(MANIFEST)
        if sha256(manifest).hexdigest() != trusted['manifest_sha256']:
            raise ValueError('Sidecar index differs from the release receipt.')
        files = json.loads(manifest)
        names = archive.namelist()
        if len(files) != trusted['files'] or len(names) != len(set(names)) or set(names) != {MANIFEST,*files}:
            raise ValueError('Unexpected ZIP inventory.')
        for name,key in files.items():
            if not safe_name(name):
                raise ValueError('Sidecar contains an unexpected path.')
            with archive.open(name) as handle:
                if file_digest(handle,'sha256').hexdigest()!=key:
                    raise ValueError(f'Sidecar entry differs: {name}')
        if extract:
            resolved_root = ROOT.resolve()
            for name,key in files.items():
                path=ROOT / name
                if not path.resolve().is_relative_to(resolved_root) or (path.exists() and digest(path)!=key):
                    raise ValueError(f'Unexpected or modified existing destination: {name}')
            for name in files:
                path=ROOT / name
                if not path.exists():
                    path.parent.mkdir(parents=True,exist_ok=True)
                    with path.open('xb') as handle:
                        handle.write(archive.read(name))
    print(f'Verified {len(files)} evidence SHA-256 entries.' + (' Installed evidence.' if extract else ''))


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('build','verify-zip','extract'))
    parser.add_argument('zip',type=Path)
    args=parser.parse_args()
    if args.action=='build':
        build(args.zip)
    else:
        verify(args.zip,extract=args.action=='extract')
