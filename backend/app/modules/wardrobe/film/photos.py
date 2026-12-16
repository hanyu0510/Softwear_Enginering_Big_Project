from pathlib import Path

import numpy as np
import skia
from PIL import Image, ImageOps, ImageFilter, ImageDraw

from app.core.config import ROOT

MODEL = ROOT / "data/tools/recap-u2netp.onnx"


def segmenter():
    if not MODEL.is_file():
        return None
    import onnxruntime as ort
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    return ort.InferenceSession(str(MODEL), opts, providers=["CPUExecutionProvider"])


def sticker(path: Path, net, category):
    with Image.open(path) as source:
        source.draft("RGB", (900, 900))
        photo = ImageOps.exif_transpose(source).convert("RGBA")
    photo.thumbnail((840, 840), Image.Resampling.LANCZOS)
    mask = photo.getchannel("A")
    # Preserve thin straps and fringes as framed photos.
    if mask.getextrema()[0] == 255 and net and category not in {"包", "配饰"}:
        small = photo.convert("RGB").resize((320, 320), Image.Resampling.LANCZOS)
        pixels = np.asarray(small, dtype=np.float32)
        pixels /= max(1, pixels.max())
        pixels -= (.485, .456, .406)
        pixels /= (.229, .224, .225)
        out = net.run(None, {net.get_inputs()[0].name: pixels.transpose(2, 0, 1)[None]})[0][0, 0]
        mask = Image.fromarray(np.uint8(np.clip((out - .28) / .44, 0, 1) * 255)).resize(photo.size)
    # Use a framed photo when foreground separation isn't available or fails.
    if not 8 < np.mean(mask) < 230:
        mask = Image.new("L", photo.size)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, photo.width-1, photo.height-1),
                                                min(photo.size)//10, fill=255)
    photo.putalpha(mask)
    photo = ImageOps.expand(photo.crop(mask.getbbox()), 16)
    edge = photo.getchannel("A").filter(ImageFilter.MaxFilter(15)).filter(ImageFilter.GaussianBlur(1))
    backing = Image.new("RGBA", photo.size, "#fffdf6")
    backing.putalpha(edge)
    backing.alpha_composite(photo)
    return skia.Image.MakeFromEncoded(skia.Data.MakeWithCopy(_png(backing)))


def _png(image):
    from io import BytesIO
    data = BytesIO()
    image.save(data, "PNG", compress_level=1)
    return data.getvalue()
