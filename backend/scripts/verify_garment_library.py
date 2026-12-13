"""Check every indexed image in the team dataset without model/API calls."""
import hashlib
import json
from pathlib import Path
from PIL import Image
from scripts.visualization_paths import GARMENT_ROOT

def verify(root=GARMENT_ROOT):
    root=Path(root).resolve()
    rows=json.loads((root/'images.json').read_text(encoding='utf-8'))
    if len(rows)!=1189 or len({r['file_path'] for r in rows})!=len(rows):raise ValueError('Library count/paths mismatch')
    for row in rows:
        p=(root/row['file_path']).resolve()
        if not p.is_relative_to(root):raise ValueError('Image path escapes dataset')
        if hashlib.sha256(p.read_bytes()).hexdigest()!=row['sha256']:raise ValueError('Image hash mismatch: '+row['file_path'])
        with Image.open(p) as image:image.verify()
    actual={p.relative_to(root).as_posix() for p in root.rglob('*') if p.suffix.lower() in {'.jpg','.jpeg','.png','.webp'}}
    if actual!={r['file_path'] for r in rows}:raise ValueError('Unindexed or missing images')
    return {'verifiedImages':len(rows),'allHashesMatch':True,'allImagesDecode':True}

if __name__=='__main__':print(json.dumps(verify()))
