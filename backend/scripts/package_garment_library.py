"""Package the existing local dataset for team checkout; no network requests."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import shutil

from scripts.import_visualization_garments import write_json
from scripts.visualization_paths import REPO_ROOT,GARMENT_ROOT

CATEGORIES={'tops':'tops','long_sleeves':'tops','graphic_tees':'tops','sweaters':'tops',
            'sweatshirts_hoodies':'tops','pants':'bottoms','jeans':'bottoms','skirts':'bottoms',
            'shorts':'bottoms','intimates':'other'}

def package(source,destination):
    source=Path(source).resolve();destination=Path(destination).resolve()
    if not destination.is_relative_to(REPO_ROOT) or source==destination:
        raise ValueError('Package destination must be inside this repository and distinct from source')
    details=json.loads((source/'xiaohongshu/95579358286/items.json').read_text(encoding='utf-8'))
    ready=[r for r in details if r['review_status']=='auto_checked' and not r['duplicate_of']]
    rows=[]
    for n,r in enumerate(ready,1):
        relative='xiaohongshu/'+str(Path(r['file_path']).relative_to('assets/xiaohongshu')).replace('\\','/')
        known_issue=n in {28,380}
        rows.append({'id':r['asset_id'],'catalog_index':n,'name':r['name'],'title':r['name'],
                     'category':r['category'],'subcategory':r['subcategory'],'color':r.get('color'),
                     'style':r.get('style') or [],'source':'xiaohongshu','source_group':r['note_id'],
                     'source_url':'https://www.xiaohongshu.com/explore/'+r['note_id'],
                     'file_path':relative,'sha256':r['sha256'],'eligible':not known_issue,
                     'review_status':'needs_foreground_review' if known_issue else 'auto_checked',
                     'input_kind':'isolated_crop','_source':str(source/r['file_path'])})
    with (source/'images.csv').open(encoding='utf-8-sig',newline='') as f:brandy=list(csv.DictReader(f))
    first_indices={pid:996+n for n,pid in enumerate(sorted({r['product_id'] for r in brandy}))}
    extra_index=1036
    for r in brandy:
        first=r['image_position']=='1'
        idx=first_indices[r['product_id']] if first else extra_index
        if not first:extra_index+=1
        p=source/r['file_path']
        rows.append({'id':'brandy_'+r['product_id']+('' if first else '_'+r['image_position']),
                     'catalog_index':idx,'name':r['title'],'title':r['title'],
                     'category':CATEGORIES[r['category']],'subcategory':r['category'],'color':None,
                     'style':[],'source':'brandy','source_group':r['product_id'],
                     'source_url':r['product_url'],'file_path':'brandy/'+r['file_path'],
                     'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'eligible':False,
                     'review_status':'pending','input_kind':'product_photo','_source':str(p)})
    assert len(rows)==1189 and len({r['catalog_index'] for r in rows})==1189
    for r in rows:
        p=Path(r.pop('_source'));target=destination/r['file_path']
        if hashlib.sha256(p.read_bytes()).hexdigest()!=r['sha256']:raise ValueError('Source hash mismatch')
        target.parent.mkdir(parents=True,exist_ok=True)
        if target.exists():
            if hashlib.sha256(target.read_bytes()).hexdigest()!=r['sha256']:raise ValueError('Existing package image differs')
        else:shutil.copy2(p,target)
    rows.sort(key=lambda r:r['catalog_index'])
    write_json(destination/'images.json',rows)
    fields=['file_path','category','title','color','style','source','source_url','id','catalog_index','review_status','sha256']
    with (destination/'images.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');writer.writeheader()
        writer.writerows({**r,'color':r.get('color') or '', 'style':json.dumps(r['style'],ensure_ascii=False)} for r in rows)
    summary={'imageCount':len(rows),'sources':dict(Counter(r['source'] for r in rows)),
             'categories':dict(Counter(r['category'] for r in rows)),
             'reviewStatuses':dict(Counter(r['review_status'] for r in rows)),
             'totalBytes':sum((destination/r['file_path']).stat().st_size for r in rows),
             'description':'1189 reference images, not 1189 unique product designs; Brandy has 40 products / 194 views.'}
    write_json(destination/'summary.json',summary)
    print(json.dumps(summary,ensure_ascii=False))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--source',type=Path,required=True)
    args=parser.parse_args();package(args.source,GARMENT_ROOT)
