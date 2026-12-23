import hashlib
import json
from pathlib import Path

DIRECTORY = Path(__file__).with_name('prompts')


# Position cues apply to the image they are paired with, never incidental items.
PHOTO_POSITIONS = {
    'tops': 'Wear on the upper body. Match sleeve length, neckline and graphic placement. If layered under a jacket, show the collar or front at the opening.',
    'bottoms': 'Wear from the waist down. Match the exact hem length, leg shape, pattern and color.',
    'outerwear': 'Wear this as a separate visible layer over the top. Both arms must be in the jacket sleeves. Keep its collar, hem and cuffs legible. Leave the front partly open when needed to show the selected inner layer.',
    'dress': 'Wear on the torso and lower body. Preserve neckline, sleeves and skirt length.',
    'shoes': 'Wear the exact reference on both feet. Match toe shape, closure, stripes or other panels, sole shape and sole colors. Leave both shoes fully in frame and visible under the hem.',
}

BAG_POSITIONS = (
    (('双肩', '背包', 'backpack'), 'Wear the bag on the back, supported by both straps in contact with the shoulders.'),
    (('斜挎', 'crossbody', 'cross-body'), 'Wear the original strap diagonally across the torso from shoulder to bag, in continuous contact with the body.'),
    (('手提', '托特', 'handbag', 'tote', 'top-handle'),
     'Place the bag in the model’s LEFT hand (right side of the photograph). Curl the fingers around the original handle with the thumb opposite. '
     'The handle passes through the closed grip with no air gap. The bag hangs under that grip at the outside of the thigh.'),
    (('单肩', '肩背', '肩包', '腋下', 'shoulder bag'),
     'Rest the original strap on the model’s LEFT shoulder and let the bag hang from the taut strap against the side of the ribcage or hip. '
     'Keep the strap visibly in contact with the shoulder and connected to the bag.'),
)


HEADWEAR_NAMES = ('帽', '头巾', '头纱', '头带', '发箍', 'headband', 'cap', 'hat', 'beret', 'headscarf', 'veil', 'beanie')
BARE_HEAD = (
    'Headwear count: 0. Show the uncovered crown and visible hair from the forehead to the top of the head. '
    'Do not add any cap, hat, hood, scarf, headband or other head covering. Leave any garment hood down. '
    'Do not reuse the bag or garment color or fabric to create an accessory.'
)
SELECTED_HEADWEAR = (
    'Only the headwear in the numbered headwear references is allowed. Wear the exact referenced item '
    'on the head. Preserve its shape, color and any front mark. Keep the entire item in frame.'
)
ACCESSORY_POSITIONS = (
    (('项链', '吊坠', 'necklace', 'pendant'), 'Wear at the neck. Keep the chain and pendant visible against the neckline.'),
    (('耳环', '耳坠', '耳饰', '耳钉', 'earring'), 'Wear the earrings at the ears. Tuck hair behind the ears so the reference details remain visible.'),
    (('丝带', '发饰', '发夹', 'ribbon', 'hair clip'), 'Wear this in the hair where the actual shape and color can be seen from the camera.'),
)


def is_headwear(reference):
    name = (reference.get('name') or '').casefold()
    return reference.get('category') == 'accessory' and any(word in name for word in HEADWEAR_NAMES)


def photo_position(reference):
    name = (reference.get('name') or '').casefold()
    category = reference.get('category')
    if category == 'bag':
        for words, placement in BAG_POSITIONS:
            if any(word in name for word in words):
                break
        else:
            placement = ('Choose how to carry it based on its original construction. A short handle must be held in a closed hand, '
                         'a shoulder strap must rest on the shoulder, and a handleless clutch must be visibly held against the palm.')
        return (placement + ' Preserve the original size, shape, handles and hardware. '
                'Show visible contact between the hand and handle or between the body and strap. Keep the entire bag in frame.')
    if category == 'accessory':
        if is_headwear(reference):
            return SELECTED_HEADWEAR
        for words, instruction in ACCESSORY_POSITIONS:
            if any(word in name for word in words):
                return instruction
        return 'Wear this accessory in the position indicated by its shape. Keep it visible.'
    return PHOTO_POSITIONS.get(category, 'Use only the named garment visible in this exact image.')


def render(style,references,implementation='AI',avatar_reference=None,model_reference=None,recommendation=None):
    base = (DIRECTORY / 'base.txt').read_text(encoding='utf-8')
    suffix = '_SUBJECT' if implementation == 'HYBRID' else ''
    specialized = (DIRECTORY / f'{style}{suffix}.txt').read_text(encoding='utf-8')
    avatar_rules = (DIRECTORY / 'pixel_base_identity.txt').read_text(encoding='utf-8') if avatar_reference else ''
    model_rules=(DIRECTORY/'realistic_model_identity.txt').read_text(encoding='utf-8') if model_reference else ''
    if style == 'REALISTIC_MODEL' and implementation == 'HYBRID':
        # Do not combine a board-generation prompt with a subject-only prompt.
        return render_photo(specialized, references, model_rules, model_reference)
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


def render_photo(instructions, references, identity, model_reference):
    offset = int(bool(model_reference))
    inventory = [
        {
            'image': index + 1 + offset,
            'name': reference.get('name'),
            'category': reference.get('category'),
            'how_to_wear': photo_position(reference),
        }
        for index, reference in enumerate(references)
    ]
    # The reference photos are the visual authority. The earlier recommendation
    # prose can suggest styling extras and is deliberately excluded.
    headwear = [item['image'] for item, reference in zip(inventory, references) if is_headwear(reference)]
    headwear_rule = (
        f'Headwear image numbers: {headwear}. {SELECTED_HEADWEAR}' if headwear else BARE_HEAD
    )
    layout = {'reference_count': len(inventory), 'items_on_model': inventory}
    review = 'Before returning the photo, compare the model from head to toe against every numbered reference. Correct omissions and substitutions within this same image.'
    if any(item['category'] == 'bag' for item in inventory):
        review += (' Trace the bag’s weight up from its body to the handle or strap and into the hand or shoulder. '
                   'If there is a gap, move the hand or bag so they touch. A bag hovering beside the leg is incorrect.')
    prompt = '\n'.join((instructions.strip(), headwear_rule, identity.strip(),
                        'REQUIRED ON-BODY REFERENCES:', json.dumps(layout, ensure_ascii=False),
                        review))
    version_source = instructions + identity + repr(PHOTO_POSITIONS) + repr(BAG_POSITIONS) + repr(ACCESSORY_POSITIONS) + headwear_rule + review
    version = 'v4-' + hashlib.sha256(version_source.encode()).hexdigest()[:12]
    return prompt, version
