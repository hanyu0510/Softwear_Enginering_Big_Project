"""Full-catalog local API experiment: fixed plans x three presentation types.

Three plans x (pixel hybrid, AI collage, original-pixel collage, model C1 hybrid).
Nine Turbo requests maximum. Existing results and previous budgets stay intact.
"""
import argparse
from collections import Counter
import hashlib
import html
from io import BytesIO
import json
import os
from pathlib import Path
import time
import zipfile

from PIL import Image,ImageDraw
from fastapi.testclient import TestClient
from scripts.import_visualization_garments import api,write_json,all_items
from scripts.visualization_preview_helpers import font,put_image
from scripts.visualization_paths import REPO_ROOT,GARMENT_ROOT,EXPERIMENT_ROOT

PROJECT=REPO_ROOT
ROOT=EXPERIMENT_ROOT/'turbo_three_styles_20261213'
GARMENT=GARMENT_ROOT
USER='materials_three_styles_20261213'
VARIANTS=[('pixel_avatar','PIXEL_AVATAR','HYBRID','像素角色'),
          ('collage_ai','OUTFIT_COLLAGE','AI','AI单品拼贴'),
          ('collage_composition','OUTFIT_COLLAGE','COMPOSITION','原图程序拼贴'),
          ('realistic_model','REALISTIC_MODEL','HYBRID','真人模特 C1')]
CASES=[('pink_y2k','粉色千禧街头',
        '去咖啡店和朋友见面拍照，想穿粉色千禧街头风，请围绕指定背心、粉包、帽子和手链搭配协调的裤子、鞋，外套仅在合适时加入。',
        'Y2K、粉色、银色、做旧牛仔',[476,490,485,479]),
       ('rl_preppy','清爽学院日常',
        '去学校上课，想穿清爽的拉夫劳伦学院风，请围绕指定白色Polo、白包、方表和耳饰选择协调下装、鞋及合适外套。',
        '简洁学院、白色、藏青、柔和配色',[208,217,211,925]),
       ('gothic_rock','暗黑银饰街头',
        '日常出门看演出，想穿暗黑银饰街头风，请保留指定黑色T恤、铆钉包、银色项链和黑框眼镜，搭配合适裤子、鞋及外套。',
        '黑色、银色、棕色皮革、复古街头',[622,234,621,627])]

def app_context():
    ROOT.mkdir(parents=True,exist_ok=True)
    runtime=ROOT/'runtime';runtime.mkdir(exist_ok=True)
    os.environ['DATABASE_URL']='sqlite:///'+(runtime/'test.sqlite3').as_posix()
    os.environ['UPLOAD_DIR']=(runtime/'uploads').as_posix()
    os.environ['APP_ENV']='development'
    from app.core.config import get_settings
    get_settings.cache_clear()
    original=get_settings()
    from urllib.parse import urlsplit
    host=urlsplit(original.llm_base_url)
    settings=original.model_copy(update={
        'image_generation_base_url':original.image_generation_base_url or f'{host.scheme}://{host.netloc}/api/v1',
        'image_generation_model':'qwen-image-2.1-turbo','visualization_width':768,'visualization_height':1024,
        'visualization_daily_limit':9,'wardrobe_ai_provider':'disabled',
        'realistic_model_consistency':'PROMPT'})
    from app.main import create_app
    return TestClient(create_app(settings),headers={'Authorization':'Bearer dev:'+USER})

def source_path(row):
    p=Path(row['file_path'])
    return p if p.is_absolute() else GARMENT/p

def prepare(client):
    path=ROOT/'manifest.json'
    m=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {
        'round':'turbo-three-styles-20261213','model':'qwen-image-2.1-turbo','imageRequestLimit':9,
        'previousThreadId':'01a2682f-c331-78d3-965d-a54590fb1c14',
        'styles':['PIXEL_AVATAR','OUTFIT_COLLAGE','REALISTIC_MODEL'],
        'mode':'real_in_process_HTTP_API_in_separate_local_development_database',
        'identityMode':'existing development identity; no production account accessed',
        'outfits':[],'results':[]}
    catalog=json.loads((GARMENT/'images.json').read_text(encoding='utf-8'))
    import_path=ROOT/'import.json'
    records=json.loads(import_path.read_text(encoding='utf-8')) if import_path.exists() else {}
    # Source classifications are automatically checked, not all manually reviewed.
    # Preserve unprepared old photos as pending and reject known contaminated crops.
    excluded={28,380}
    valid_styles={'minimal','street','sweet','formal','casual','vintage','sporty'}
    for n,row in enumerate(catalog,1):
        if row['id'] in records:continue
        raw=source_path(row).read_bytes()
        assert hashlib.sha256(raw).hexdigest()==row['sha256']
        upload=api(client,'POST','/api/v1/uploads/image',files={'file':(source_path(row).name,raw)})
        confirmed=row['eligible'] and row['catalog_index'] not in excluded
        item=api(client,'POST','/api/v1/items',json={
            'imageFileId':upload['fileId'],'name':row['name'][:120],'category':row['category'],
            'color':(row.get('color') or '')[:32] or None,
            'style':[s for s in row.get('style',[]) if s in valid_styles],
            'verifyStatus':'confirmed' if confirmed else 'pending'})
        records[row['id']]={'itemId':item['id'],'catalogIndex':row['catalog_index'],
                            'sourceSha256':row['sha256'],'status':item['verify_status'],
                            'confirmationMethod':'existing dataset metadata; selected outputs visually reviewed separately'}
        if n%25==0:
            write_json(import_path,records);print('imported',n,'/',len(catalog),flush=True)
    write_json(import_path,records)
    before=all_items(client)
    m['importSummary']={'catalogCount':len(catalog),'apiItemCount':len(before),
                        'statuses':dict(Counter(i['verify_status'] for i in before))}
    index_map={r['catalog_index']:records[r['id']]['itemId'] for r in catalog}
    reverse={records[r['id']]['itemId']:r for r in catalog}
    for key,name,scene,style,locks in CASES:
        if any(o['id']==key for o in m['outfits']):continue
        request={'sceneText':scene,'styleText':style,'wardrobeScope':'owned',
                 'locked_items':[{'source':'owned','id':index_map[i]} for i in locks]}
        start=time.monotonic()
        failure_path=ROOT/(key+'_recommendation_failure.json')
        attempt_suffix='-retry1' if failure_path.exists() else ''
        rec=api(client,'POST','/api/v1/recommendations',json=request,
                headers={'Idempotency-Key':'three-styles-20261213-rec-'+key+attempt_suffix})
        rec=api(client,'GET','/api/v1/recommendations/'+rec['id'])
        if rec['modelStatus']!='generated':
            write_json(failure_path if not attempt_suffix else ROOT/(key+'_recommendation_retry_failure.json'),rec)
            raise RuntimeError('Recommendation LLM did not complete; no images submitted')
        ids=[i['id'] for i in rec['items']]
        if not set(index_map[i] for i in locks)<=set(ids):raise RuntimeError('Locked item omitted')
        if len(ids)>9:raise RuntimeError('Fixed avatar and garments exceed reference limit')
        directory=ROOT/key/'original_garments';directory.mkdir(parents=True,exist_ok=True)
        inputs=[]
        for item_id in ids:
            item=api(client,'GET','/api/v1/items/'+item_id)
            response=client.get(item['image_url']);response.raise_for_status()
            target=directory/(item_id+'.png');target.write_bytes(response.content)
            inputs.append({**item,'localPath':target.relative_to(ROOT).as_posix(),
                           'sha256':hashlib.sha256(response.content).hexdigest(),
                           'sourceAsset':reverse[item_id]})
        outfit={'id':key,'name':name,'request':request,'recommendation':rec,
                'recommendationId':rec['id'],'recommendationVersion':rec['recommendationVersion'],
                'garmentIds':ids,'requiredItemIds':[index_map[i] for i in locks],
                'inputs':inputs,'recommendationDurationMs':round((time.monotonic()-start)*1000)}
        write_json(ROOT/key/'recommendation.json',outfit)
        m['outfits'].append(outfit);write_json(path,m)
        print('recommendation',key,'generated',len(ids),flush=True)
    write_json(path,m)
    board=Image.new('RGB',(1800,990),'#f4f3ef');draw=ImageDraw.Draw(board)
    for n,o in enumerate(m['outfits']):
        y=n*330;draw.text((15,y+5),o['name'],font=font(24),fill='#24362e')
        for col,i in enumerate(o['inputs']):
            x=col*200;put_image(board,ROOT/i['localPath'],(x+8,y+40,184,235))
            draw.text((x+8,y+280),i['name'][:11],font=font(14),fill='#333')
            draw.text((x+8,y+304),str(i['sourceAsset']['catalog_index'])+' / '+i['category'],font=font(12),fill='#777')
    board.save(ROOT/'selected_inputs.jpg',quality=92)
    return m

def generate(client,m):
    ledger_path=ROOT/'request_budget.json'
    ledger=json.loads(ledger_path.read_text(encoding='utf-8')) if ledger_path.exists() else {'limit':9,'records':{}}
    # Free compositions first, so input/mask failures are visible before paid work.
    ordered=[VARIANTS[2],VARIANTS[0],VARIANTS[1],VARIANTS[3]]
    for variant,style,implementation,label in ordered:
        for outfit in m['outfits']:
            key=outfit['id']+'-'+variant
            if any(r['key']==key for r in m['results']):continue
            if implementation!='COMPOSITION':
                if key in ledger['records']:continue
                if len(ledger['records'])>=9:raise RuntimeError('Nine-call cap reached')
                ledger['records'][key]={'state':'RESERVED','model':m['model']}
                write_json(ledger_path,ledger)
            body={'recommendationId':outfit['recommendationId'],'recommendationVersion':outfit['recommendationVersion'],
                  'style':style,'implementation':implementation}
            if style=='REALISTIC_MODEL':body['modelConsistency']='PROMPT'
            result=api(client,'POST','/api/v1/outfit/visualizations',json=body,
                       headers={'Idempotency-Key':'three-styles-20261213-'+key})
            row={'key':key,'outfitId':outfit['id'],'variant':variant,'label':label,**result}
            m['results'].append(row);write_json(ROOT/'manifest.json',m)
            until=time.monotonic()+240
            while result['status'] in {'PENDING','PROCESSING'} and time.monotonic()<until:
                time.sleep(.5)
                result=api(client,'GET','/api/v1/outfit/visualizations/'+result['taskId'])
            row.update(result)
            assert set(result['garmentIds'])==set(outfit['garmentIds'])
            assert result['recommendationVersion']==outfit['recommendationVersion']
            if result['status']=='SUCCESS':
                output=ROOT/outfit['id']/(variant+'.png')
                raw=client.get(result['imageUrl']);raw.raise_for_status();output.write_bytes(raw.content)
                row['localPath']=output.relative_to(ROOT).as_posix()
                row['sha256']=hashlib.sha256(raw.content).hexdigest()
                if result.get('subjectImageUrl'):
                    p=output.with_name(variant+'_subject.png')
                    response=client.get(result['subjectImageUrl']);response.raise_for_status();p.write_bytes(response.content)
                    row['subjectPath']=p.relative_to(ROOT).as_posix()
                (ROOT/outfit['id']/(variant+'_prompt.txt')).write_text(result['prompt'],encoding='utf-8')
            if implementation!='COMPOSITION':
                ledger['records'][key].update({'state':row['status'],'taskId':row['taskId'],
                    'providerRequestId':row.get('providerRequestId'),'providerCalls':row['providerCalls']})
                write_json(ledger_path,ledger)
            write_json(ROOT/'manifest.json',m)
            print(key,row['status'],row.get('durationMs'),row.get('error'),flush=True)
    preview(m)

def preview(m):
    overview=Image.new('RGB',(2400,2700),'#f4f3ef');draw=ImageDraw.Draw(overview)
    sections=[]
    for n,o in enumerate(m['outfits']):
        cards=[]
        for col,(variant,style,implementation,label) in enumerate(VARIANTS):
            row=next((r for r in m['results'] if r['outfitId']==o['id'] and r['variant']==variant),None)
            x=col*600;y=n*900
            draw.text((x+15,y+8),o['name']+' · '+label,font=font(23),fill='#253a30')
            if row and row.get('localPath'):
                put_image(overview,ROOT/row['localPath'],(x+10,y+55,580,775))
                draw.text((x+15,y+845),f'{row["durationMs"]/1000:.2f}s · '+('Turbo' if implementation!='COMPOSITION' else '原图合成'),font=font(20),fill='#555')
                photo=f'<a href="{row["localPath"]}"><img src="{row["localPath"]}"></a>'
            else:photo='<p>'+html.escape(str(row and row.get('status') or '待生成'))+'</p>'
            review=html.escape((row or {}).get('manualReview','待逐张检查'))
            cards.append('<article><h3>'+label+'</h3>'+photo+'<p>'+review+'</p></article>')
        source=''.join('<a href="'+i['localPath']+'"><img title="'+html.escape(i['name'])+'" src="'+i['localPath']+'"></a>' for i in o['inputs'])
        sections.append('<section><h2>'+o['name']+'</h2><p>'+html.escape(o['request']['sceneText'])+'</p><p>'+html.escape(o['recommendation']['reason'])+'</p><div class="inputs">'+source+'</div><div class="results">'+''.join(cards)+'</div><details><summary>真实推荐 ID、必选项、原图哈希和 Prompt</summary><pre>'+html.escape(json.dumps({'recommendationId':o['recommendationId'],'recommendationVersion':o['recommendationVersion'],'garmentIds':o['garmentIds'],'requiredItemIds':o['requiredItemIds']},ensure_ascii=False,indent=2))+'</pre></details></section>')
    overview.save(ROOT/'overview.jpg',quality=92)
    page='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>三种展示类型 · Turbo全素材测试</title><style>body{font:15px system-ui;background:#f4f3ef;color:#24362e;margin:24px}section{margin:32px 0}.results{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px}article{padding:12px;background:white;border-radius:12px}article img{width:100%}.inputs{display:flex;gap:8px;height:160px;overflow-x:auto}.inputs img{height:155px;max-width:190px;object-fit:contain}pre{white-space:pre-wrap;overflow-wrap:anywhere}h3{font-size:17px}@media(max-width:950px){.results{grid-template-columns:repeat(2,minmax(0,1fr))}}</style><h1>像素角色 / 单品拼贴 / 真人模特</h1><p>3份真实Qwen推荐，每份固定同一衣物ID与原图。拼贴分别比较AI和原图程序合成。固定短发像素角色；真人采用昨天保留的C1固定人物设定。9次Turbo上限，无自动重试。</p><p><a href="overview.jpg">全部12图总览</a> · <a href="README.md">测试说明</a></p>'+''.join(sections)+'</html>'
    (ROOT/'preview.html').write_text(page,encoding='utf-8')

def repair_composition(client,m):
    """A free mask correction; no image-provider or recommendation requests."""
    outfit=next(o for o in m['outfits'] if o['id']=='rl_preppy')
    row=next(r for r in m['results'] if r['key']=='rl_preppy-collage_composition')
    if row['status']=='SUCCESS':return
    masks={i['id']:[[0,0],[1,0],[1,1],[0,1]] for i in outfit['inputs']}
    coat=next(i for i in outfit['inputs'] if i['sourceAsset']['catalog_index']==28)
    # Keep the complete coat; exclude incidental earrings and a neighboring
    # crop fragment in the right-hand source margins. Original stays untouched.
    masks[coat['id']]=[[0,0],[.90,0],[.90,.68],[.74,.68],[.74,1],[0,1]]
    body={'recommendationId':outfit['recommendationId'],'recommendationVersion':outfit['recommendationVersion'],
          'style':'OUTFIT_COLLAGE','implementation':'COMPOSITION','subjectMasks':masks}
    result=api(client,'POST','/api/v1/outfit/visualizations',json=body,
        headers={'Idempotency-Key':'three-styles-20261213-rl-composition-mask-v1'})
    while result['status'] in {'PENDING','PROCESSING'}:
        time.sleep(.25);result=api(client,'GET','/api/v1/outfit/visualizations/'+result['taskId'])
    if result['status']!='SUCCESS':raise RuntimeError('Free composition correction failed')
    m.setdefault('failedAttempts',[]).append(dict(row))
    row.update(result)
    raw=client.get(result['imageUrl']);raw.raise_for_status()
    path=ROOT/outfit['id']/'collage_composition.png';path.write_bytes(raw.content)
    row.update(localPath=path.relative_to(ROOT).as_posix(),sha256=hashlib.sha256(raw.content).hexdigest(),
               maskCorrection='Original coat foreground retained; incidental earrings/right-edge fragment excluded')
    write_json(ROOT/'manifest.json',m);preview(m)
    print('Free composition correction SUCCESS; providerCalls =',row['providerCalls'],flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--phase',choices=['prepare','generate','preview','repair-composition'],default='prepare')
    args=parser.parse_args()
    if args.phase=='preview':preview(json.loads((ROOT/'manifest.json').read_text(encoding='utf-8')))
    else:
        with app_context() as client:
            m=prepare(client)
            if args.phase=='generate':generate(client,m)
            elif args.phase=='repair-composition':repair_composition(client,m)
