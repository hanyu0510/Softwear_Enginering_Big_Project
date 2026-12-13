import json
from unittest.mock import Mock

from scripts import import_team_test_wardrobe as importer

def test_explicit_confirmation_filters_source_tags_and_preserves_unreviewed_and_confirmed_items(tmp_path,monkeypatch):
    rows=[{'file_path':'auto.png','review_status':'auto_checked','name':'A','category':'tops',
           'color':'粉色','style':['classic','casual']},
          {'file_path':'pending.png','review_status':'pending'},
          {'file_path':'existing.png','review_status':'auto_checked','name':'Existing','category':'tops',
           'color':'白','style':['casual']}]
    (tmp_path/'images.json').write_text(json.dumps(rows),encoding='utf-8')
    monkeypatch.setattr(importer,'verify',lambda source:{'verifiedImages':3})
    report={'validImages':3,'imported':2,'skipped':1,'failed':0,'beforeCount':1,'afterCount':3,
            'files':[{'file':r['file_path'],'garmentId':r['file_path']} for r in rows]}
    monkeypatch.setattr(importer,'import_garments',lambda *a,**kw:report)
    calls=[]
    def api(client,method,path,**kwargs):
        calls.append((method,path,kwargs))
        return {'id':path.rsplit('/',1)[-1], 'verify_status':'confirmed' if 'existing' in path else 'pending'}
    monkeypatch.setattr(importer,'api',api)
    importer.run(Mock(),tmp_path,tmp_path/'report.json',delay=0,confirm_auto_checked=True)
    patches=[c for c in calls if c[0]=='PATCH']
    assert len(patches)==1 and patches[0][2]['json']['style']==['casual']
    assert not any('pending.png' in c[1] for c in calls)
    assert not any('existing.png' in c[1] and c[0]!='GET' for c in calls)
    assert report['confirmation']['itemCount']==2
    assert report['confirmation']['pendingSourcesNotAutoConfirmed']==1
