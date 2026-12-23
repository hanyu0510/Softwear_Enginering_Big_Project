import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import imageio_ffmpeg
import skia
from PIL import Image, ImageOps

from app.core.errors import ApiError

from .photos import segmenter, sticker
from .scenes import Film

FPS = 30


def render(story, dest: Path, width=720, *, sheet=False):
    net = segmenter()
    photos = {}
    for i in story.selected():
        item = story.items[i]
        try:
            photos[i] = sticker(item.photo, net, item.category)
        except (OSError, Image.DecompressionBombError) as exc:
            raise ApiError(40001, f"无法读取「{item.name}」的照片，请更换图片再试") from exc
    for j, path in enumerate(story.wall):
        try:
            with Image.open(path) as source:
                source.draft("RGB", (224, 224))
                thumb = ImageOps.exif_transpose(source).convert("RGBA")
            thumb.thumbnail((224, 224), Image.Resampling.LANCZOS)
            photos[-1-j] = skia.Image.frombytes(thumb.tobytes(), thumb.size, skia.ColorType.kRGBA_8888_ColorType)
        except (OSError, Image.DecompressionBombError) as exc:
            raise ApiError(40001, "照片墙有一张图片无法读取，请检查衣物照片") from exc
    film = Film(360 if sheet else width, story, photos)
    if sheet:
        page = Image.new("RGB", (1080, 1440))
        times = [1.2, 2.53, 4.6, 6.1, 7.7, 11.1, 13.9, 16.3, 18.1, 19.9, 22, 25]
        if story.review:
            times = ([1.2, 6, 10.8, 13.7, 18, 22, 29, 32, 36, 40, 44, 47] if story.wall
                     else [1.2, 6, 10.8, 13.7, 17, 20, 22, 24, 26, 28, 32, 35])
        elif story.wall:
            times = [1.2, 4.6, 7.7, 12.5, 15.6, 18.2, 20.3, 23, 26, 30, 34, 37]
        for j, t in enumerate(times):
            frame = Image.frombytes("RGBA", (360, 640), film.frame(t).tobytes(), "raw",
                                    film.pixel_format.upper()).resize((270, 480), Image.Resampling.LANCZOS)
            page.paste(frame, (j%4*270, j//4*480))
        page.save(dest, quality=93)
        return
    from .score import score
    with TemporaryDirectory() as tmp:
        wav = Path(tmp)/"music.wav"
        score(wav, film.duration)
        cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", "-f", "rawvideo",
               "-pix_fmt", film.pixel_format, "-s", f"{width}x{width*16//9}", "-r", str(FPS),
               "-i", "pipe:0", "-i", str(wav), "-c:v", "libx264", "-preset", "fast",
               "-threads", "4", "-crf", "23", "-pix_fmt", "yuv420p", "-c:a", "aac",
               "-b:a", "112k", "-movflags", "+faststart", str(dest)]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as enc:
            for j in range(FPS*film.duration):
                enc.stdin.write(film.frame(j/FPS))
            enc.stdin.close()
            if enc.wait():
                raise RuntimeError("视频编码失败")
