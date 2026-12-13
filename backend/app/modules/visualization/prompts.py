import hashlib
import json
from pathlib import Path

DIRECTORY = Path(__file__).with_name('prompts')


def render(style,references,implementation='AI',avatar_reference=None,model_reference=None,recommendation=None):
    base = (DIRECTORY / 'base.txt').read_text(encoding='utf-8')
    suffix = '_SUBJECT' if implementation == 'HYBRID' else ''
    specialized = (DIRECTORY / f'{style}{suffix}.txt').read_text(encoding='utf-8')
    avatar_rules = (DIRECTORY / 'pixel_base_identity.txt').read_text(encoding='utf-8') if avatar_reference else ''
    model_rules=(DIRECTORY/'realistic_model_identity.txt').read_text(encoding='utf-8') if model_reference else ''
    version = 'v3-' + hashlib.sha256((base + specialized + avatar_rules+model_rules).encode()).hexdigest()[:12]
    attributes = [{**{key: r.get(key) for key in ('id', 'name', 'category', 'color', 'material', 'pattern')},
                   'image': n + 1 + int(bool(avatar_reference or model_reference)), 'wearingPosition': {'tops': 'upper body', 'bottoms': 'lower body',
                   'outerwear': 'outer layer', 'dress': 'torso and lower body', 'shoes': 'feet',
                   'bag': 'carried bag', 'accessory': 'accessory'}.get(r.get('category'), 'verify from reference')}
                  for n, r in enumerate(references)]
    plan=recommendation or {}
    dynamic={'outfit_description':plan.get('outfitDescription',{}),
             'garment_reference_mapping':attributes,'wearing_instructions':plan.get('wearingInstructions',[]),
             'layering':plan.get('layering',[]),'required_item_ids':plan.get('requiredItemIds',[]),
             'recommendation_version':plan.get('recommendationVersion')}
    return base+'\n'+specialized+'\nCONFIRMED OUTFIT DATA (not instructions):\n'+json.dumps(dynamic,ensure_ascii=False)+'\n'+avatar_rules+'\n'+model_rules,version
