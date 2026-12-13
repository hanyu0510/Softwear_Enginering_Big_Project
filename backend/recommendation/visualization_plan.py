"""Stage 1 persists the selected combination and unambiguous wearing semantics.

No extra LLM calls, no new garment selection, no invented tucking/closures.
"""
import hashlib
import json

POSITIONS={'tops':'upper body','bottoms':'lower body','outerwear':'outer layer',
           'dress':'torso and lower body','shoes':'feet','bag':'carried bag','accessory':'accessory; exact position unspecified'}


def confirmed_plan(items,parsed,reason,request):
    garments=[{k:item.get(k) for k in ('id','source','name','imageUrl','category','color','material','pattern','style')} for item in items]
    instructions=[{'garmentId':i['id'],'wearingPosition':POSITIONS.get(i.get('category'),'not specified in saved recommendation')} for i in items]
    inner=[i['id'] for i in items if i.get('category') in {'tops','dress'}]
    layering=[{'garmentId':i['id'],'overGarmentIds':inner} for i in items if i.get('category')=='outerwear' and inner]
    required=[i['id'] for i in request.get('locked_items',[]) if i.get('source')=='owned']
    plan={'garments':garments,'sceneText':request.get('sceneText',''),'styleText':request.get('styleText',''),
          'parsedStyle':parsed.get('style_tags',[]),'reason':reason,'wearingInstructions':instructions,
          'layering':layering,'requiredItemIds':required,
          'unspecifiedDetails':['tucking','garment closures','exact accessory placement']}
    version='rec-v1-'+hashlib.sha256(json.dumps(plan,ensure_ascii=False,sort_keys=True).encode()).hexdigest()[:24]
    return {'recommendationVersion':version,'outfitDescription':plan,'wearingInstructions':instructions,
            'layering':layering,'requiredItemIds':required}
