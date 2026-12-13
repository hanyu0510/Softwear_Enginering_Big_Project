"""Import the entire checked-out 1189-image library into a real test account.

Login/upload/item/confirm APIs only. No direct SQL writes or paid AI calls.
Existing account data stays present. Credentials are prompted or read from env.
"""
import argparse
import getpass
import json
import os
from pathlib import Path
from urllib.parse import urlparse

import httpx
from scripts.import_visualization_garments import api,import_garments,write_json
from scripts.verify_garment_library import verify
from scripts.visualization_paths import GARMENT_ROOT,EXPERIMENT_ROOT

def run(client,source,report_path,*,delay=.1,confirm_auto_checked=False):
    verified=verify(source)
    report=import_garments(client,source,report_path,delay,index_only=True,use_recognition=False)
    if report['validImages']!=verified['verifiedImages'] or report['failed']:
        raise RuntimeError('Full-library import incomplete; inspect the local import report')
    report['libraryVerification']=verified
    report['aiRecognitionCalls']=0
    if confirm_auto_checked:
        metadata={r['file_path']:r for r in json.loads((source/'images.json').read_text(encoding='utf-8'))}
        confirmed=[]
        for record in report['files']:
            row=metadata[record['file']]
            if row['review_status']!='auto_checked':continue
            item=api(client,'GET','/api/v1/items/'+record['garmentId'])
            if item['verify_status']!='confirmed':
                api(client,'PATCH','/api/v1/items/'+item['id'],json={
                    'name':row['name'],'category':row['category'],'color':row.get('color'),
                    'style':[s for s in row['style'] if s in {'minimal','street','sweet','formal','casual','vintage','sporty'}]})
                api(client,'POST','/api/v1/items/'+item['id']+'/confirm')
            confirmed.append(item['id'])
        report['confirmation']={'method':'operator explicitly accepts existing automatic metadata',
                                'itemCount':len(set(confirmed)),
                                'pendingSourcesNotAutoConfirmed':sum(r['review_status']!='auto_checked' for r in metadata.values())}
    write_json(report_path,report)
    return {k:report[k] for k in ('validImages','imported','skipped','failed','beforeCount','afterCount')}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url',default='http://127.0.0.1:8000')
    parser.add_argument('--email',default=os.getenv('YIDA_TEST_EMAIL') or 'test@test.com')
    parser.add_argument('--source',type=Path,default=GARMENT_ROOT)
    parser.add_argument('--report',type=Path,default=EXPERIMENT_ROOT/'team_test_account_import.json')
    parser.add_argument('--delay',type=float,default=.1)
    parser.add_argument('--confirm-auto-checked',action='store_true',help='Explicitly accept the 993 auto-checked source classifications after sampling; leaves 196 pending')
    args=parser.parse_args()
    if urlparse(args.base_url).hostname not in {'localhost','127.0.0.1','::1'}:
        parser.error('Use the local test backend; this command does not import into production')
    verify(args.source)
    password=os.getenv('YIDA_TEST_PASSWORD') or getpass.getpass('Test account password: ')
    with httpx.Client(base_url=args.base_url,timeout=180) as client:
        login=api(client,'POST','/api/v1/auth/login',json={'email':args.email,'password':password})
        client.headers['Authorization']='Bearer '+login['token']
        result=run(client,args.source,args.report,delay=max(0,args.delay),confirm_auto_checked=args.confirm_auto_checked)
    print(json.dumps(result,ensure_ascii=False))

if __name__=='__main__':main()
