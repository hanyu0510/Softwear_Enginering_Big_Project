"""Deterministic composition of original pixels; never stretches or invents clothes."""
from io import BytesIO
import math

from PIL import Image, ImageChops, ImageDraw, ImageOps

from .provider import GenerationError

COMPOSITION_VERSION = 'composition-v3'


def extract_subject(path, polygon=None):
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert('RGBA')
    if polygon:
        mask = Image.new('L', image.size, 0)
        ImageDraw.Draw(mask).polygon([(round(x * (image.width - 1)), round(y * (image.height - 1))) for x, y in polygon], fill=255)
        mask = ImageChops.multiply(mask, image.getchannel('A'))
        if not mask.getbbox():
            raise GenerationError('COMPOSITION_MASK_INVALID', '单品前景区域为空')
        image.putalpha(mask)
        return image.crop(mask.getbbox())
    if image.getchannel('A').getextrema()[0] < 255:
        box = image.getchannel('A').getbbox()
        return image.crop(box) if box else image
    rgb = image.convert('RGB')
    # Only accept consistently white perimeter images automatically. Complex
    # photographic backgrounds need a supplied garment polygon/extraction API.
    w, h = image.size
    edge = [rgb.getpixel((x, y)) for x, y in
            [(x, 0) for x in range(0, w, max(1, w // 40))] +
            [(x, h - 1) for x in range(0, w, max(1, w // 40))] +
            [(0, y) for y in range(0, h, max(1, h // 40))] +
            [(w - 1, y) for y in range(0, h, max(1, h // 40))]]
    if sum(min(p) >= 238 for p in edge) / len(edge) < .97:
        raise GenerationError('COMPOSITION_MASK_REQUIRED', '复杂背景图片需要衣物前景蒙版，未将人物照片冒充单品拼贴')
    # Keep all source pixels. Trim only empty white margins, never erase white
    # fabric or synthesize the part hidden by a reference person.
    difference = ImageChops.difference(rgb, Image.new('RGB', image.size, 'white')).convert('L')
    box = difference.point(lambda v: 255 if v > 15 else 0).getbbox()
    return image.crop(box) if box else image


def _place(canvas, subject, box):
    x, y, w, h = box
    contained = ImageOps.contain(subject, (max(1, int(w)), max(1, int(h))), Image.Resampling.LANCZOS)
    canvas.alpha_composite(contained, (int(x + (w - contained.width) / 2), int(y + (h - contained.height) / 2)))
    return (int(x+(w-contained.width)/2),int(y+(h-contained.height)/2),contained.width,contained.height)


def compose(references, paths, masks, width=1152, height=1536):
    subjects = [extract_subject(path, masks.get(ref['id'])) for ref, path in zip(references, paths)]
    canvas = Image.new('RGBA', (width, height), 'white')
    margin, gap = width * .055, width * .035
    primary = [n for n, ref in enumerate(references) if ref['category'] in {'tops', 'bottoms', 'dress', 'outerwear'}]
    primary.sort(key=lambda n: {'tops':0,'outerwear':1,'dress':2,'bottoms':3}[references[n]['category']])
    extras = [n for n in range(len(references)) if n not in primary]
    usable_w, usable_h = width - margin * 2, height - margin * 2
    primary_w = usable_w * (.72 if extras else 1)
    # Upper and lower garments occupy a loose editorial diagonal. Multiple layers
    # receive separate non-overlapping boxes, with larger area for tall garments.
    weights = [1.4 if references[n]['category'] in {'bottoms', 'dress'} else 1 for n in primary]
    cursor = margin
    height_budget = usable_h - gap * max(0, len(primary) - 1)
    for order, n in enumerate(primary):
        box_h = height_budget * weights[order] / sum(weights)
        box_w = primary_w * (.9 if len(primary) > 1 else 1)
        x = margin + (primary_w - box_w if order % 2 else 0)
        _place(canvas, subjects[n], (x, cursor, box_w, box_h))
        cursor += box_h + gap
    if not primary:
        extras = list(range(len(references)))
    if extras:
        columns = 1 if primary else min(2, len(extras))
        rows = math.ceil(len(extras) / columns)
        x0 = margin + primary_w + gap if primary else margin
        area_w = usable_w - primary_w - gap if primary else usable_w
        cell_w = (area_w - gap * (columns - 1)) / columns
        cell_h = (usable_h - gap * (rows - 1)) / rows
        for order, n in enumerate(extras):
            _place(canvas, subjects[n], (x0 + order % columns * (cell_w + gap),
                   margin + order // columns * (cell_h + gap), cell_w, cell_h))
    output = BytesIO()
    canvas.convert('RGB').save(output, 'PNG')
    return output.getvalue()


def compose_hybrid(subject_bytes, paths, style, width=1152, height=1536,references=None):
    """AI subject + unchanged reference photographs; no extra AI request."""
    canvas = Image.new('RGBA', (width,height), 'white')
    margin, gap = width*.035, width*.025
    with Image.open(BytesIO(subject_bytes)) as source:
        subject = source.convert('RGBA')
    # Remove only near-neutral empty studio margins, preserving all foreground
    # content and a safety border. This lets the actual full body fill the panel.
    rgb=subject.convert('RGB')
    corners=[rgb.getpixel(p) for p in [(0,0),(rgb.width-1,0),(0,rgb.height-1),(rgb.width-1,rgb.height-1)]]
    if all(min(color)>225 and max(color)-min(color)<20 for color in corners):
        background=tuple(round(sum(c[n] for c in corners)/4) for n in range(3))
        diff=ImageChops.difference(rgb,Image.new('RGB',rgb.size,background)).convert('L')
        box=diff.point(lambda value:255 if value>30 else 0).getbbox()
        if box:
            pad=max(8,subject.height//50)
            subject=subject.crop((max(0,box[0]-pad),max(0,box[1]-pad),min(subject.width,box[2]+pad),min(subject.height,box[3]+pad)))
    if style == 'PIXEL_AVATAR':
        panel_w = width*.25
        subject_box=_place(canvas,subject,(panel_w+2*gap,margin,width-panel_w-3*gap,height-2*margin))
        columns = 1
    else:
        panel_w = width*.21
        subject_box=_place(canvas,subject,(panel_w+gap,margin,width-2*panel_w-2*gap,height-2*margin))
        columns = 2
    rows = math.ceil(len(paths)/columns)
    card_h = min((height-2*margin-gap*(rows-1))/rows,height*.28)
    y0 = (height-(rows*card_h+(rows-1)*gap))/2
    draw = ImageDraw.Draw(canvas)
    for n,path in enumerate(paths):
        col,row = n%columns,n//columns
        x = margin if col==0 else width-margin-panel_w
        y = y0+row*(card_h+gap)
        draw.rounded_rectangle((x,y,x+panel_w,y+card_h),radius=14,fill='#f4f4f1')
        with Image.open(path) as original:
            _place(canvas,original.convert('RGBA'),(x+7,y+7,panel_w-14,card_h-14))
        if columns==2:
            # All annotations are generated by the backend, never model text.
            # Reference order is canonical by ID, not category; route arrows
            # towards the panel edge to avoid crossing the central garment.
            category=references[n].get('category') if references else None
            target={'tops':.36,'bottoms':.64,'outerwear':.4,'dress':.55,'shoes':.94,'bag':.57,'accessory':.18}.get(category,.5)
            center_y = subject_box[1]+subject_box[3]*target
            start=(x+panel_w+3,y+card_h/2) if col==0 else (x-3,y+card_h/2)
            end=(subject_box[0]+subject_box[2]*.1,center_y) if col==0 else (subject_box[0]+subject_box[2]*.9,center_y)
            control=((start[0]+end[0])/2,start[1]+(end[1]-start[1])*.15)
            curve=[]
            for step in range(31):
                t=step/30
                curve.append(((1-t)**2*start[0]+2*(1-t)*t*control[0]+t*t*end[0],
                              (1-t)**2*start[1]+2*(1-t)*t*control[1]+t*t*end[1]))
            draw.line(curve,fill='#7a8275',width=max(2,width//400))
            direction=1 if col==0 else -1
            draw.line([(end[0]-direction*12,end[1]-7),end,(end[0]-direction*12,end[1]+7)],fill='#7a8275',width=2)
    output=BytesIO()
    canvas.convert('RGB').save(output,'PNG')
    return output.getvalue()
