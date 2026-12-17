"""Real authenticated, full-library local API smoke check; no paid model calls.

Creates a disposable test account and database INSIDE repository experiment
output, preserves a pre-existing item, imports 1189 files, and repeats safely.
Does not log credentials or change the team's real test account.
"""
from collections import Counter
from io import BytesIO
import json
import os
import secrets
from uuid import uuid4
from PIL import Image
from fastapi.testclient import TestClient

from scripts.import_team_test_wardrobe import run
from scripts.import_visualization_garments import api,all_items,write_json
from scripts.visualization_paths import GARMENT_ROOT,EXPERIMENT_ROOT

def main():
    root=EXPERIMENT_ROOT/'validation'/('library_import_'+uuid4().hex[:10])
    root.mkdir(parents=True)
    os.environ['DATABASE_URL']='sqlite:///'+(root/'test.sqlite3').as_posix()
    os.environ['UPLOAD_DIR']=(root/'uploads').as_posix()
    os.environ['LLM_API_KEY']=''
    from app.core.config import Settings
    from app.main import create_app
    settings=Settings(_env_file=None,database_url=os.environ['DATABASE_URL'],upload_dir=root/'uploads',
                      wardrobe_ai_provider='disabled',llm_api_key='')
    app=create_app(settings)
    with TestClient(app) as client:
        email='library-'+uuid4().hex[:12]+'@example.com';password=secrets.token_urlsafe(24)
        api(client,'POST','/api/v1/auth/register',json={'email':email,'password':password,'nickname':'Library verification'})
        login=api(client,'POST','/api/v1/auth/login',json={'email':email,'password':password})
        client.headers['Authorization']='Bearer '+login['token']
        buf=BytesIO();Image.new('RGB',(55,67),'#f19473').save(buf,format='PNG')
        upload=api(client,'POST','/api/v1/uploads/image',files={'file':('preserved.png',buf.getvalue())})
        preserved=api(client,'POST','/api/v1/items',json={'imageFileId':upload['fileId'],
                      'name':'Preserved pre-existing item','category':'other'})
        print('Starting authenticated 1189-image import',flush=True)
        first=run(client,GARMENT_ROOT,root/'report.json',delay=0)
        assert first=={'validImages':1189,'imported':1189,'skipped':0,'failed':0,'beforeCount':1,'afterCount':1190}
        print('First import:',json.dumps(first),flush=True)
        second=run(client,GARMENT_ROOT,root/'report.json',delay=0,confirm_auto_checked=True)
        assert second['imported']==0 and second['skipped']==1189 and second['failed']==0
        assert second['beforeCount']==second['afterCount']==1190
        assert api(client,'GET','/api/v1/items/'+preserved['id'])['name']==preserved['name']
        statuses=dict(Counter(i['verify_status'] for i in all_items(client)))
        assert statuses=={'confirmed':994,'pending':196}
    app.state.orm_engine.dispose()
    result={'passed':True,'firstImport':first,'secondImport':second,'statusesIncludingPreexistingItem':statuses,
            'preexistingItemPreserved':True,'automaticMetadataAccepted':993,'unreviewedStillPending':196,
            'aiRecognitionCalls':0,'imageModelCalls':0,'authentication':'real register/login APIs in isolated database'}
    write_json(EXPERIMENT_ROOT/'validation/library_import_summary.json',result)
    print(json.dumps(result),flush=True)

if __name__=='__main__':main()
