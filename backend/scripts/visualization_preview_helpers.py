from pathlib import Path
from PIL import Image,ImageFont,ImageOps

def font(size):
    candidates=['C:/Windows/Fonts/msyh.ttc','/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc']
    for path in candidates:
        if Path(path).is_file():return ImageFont.truetype(path,size)
    return ImageFont.load_default(size=size)

def put_image(canvas,path,box):
    x,y,w,h=box
    with Image.open(path) as source:
        rgba=source.convert('RGBA');background=Image.new('RGBA',rgba.size,'white')
        background.alpha_composite(rgba)
        image=ImageOps.contain(background.convert('RGB'),(w,h),Image.Resampling.LANCZOS)
    canvas.paste(image,(x+(w-image.width)//2,y+(h-image.height)//2))
