import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import imageio_ffmpeg
from PIL import Image

from app.core.errors import ApiError

from .photos import segmenter, sticker
from .scenes import DURATION, Film

FPS = 30


def render(story, dest: Path, width=720, *, sheet=False):
    indices = set(story.gallery + [story.highlight])
    indices.update(i for _, i in story.seasons if i is not None)
    net = segmenter()
    photos = {}
    for i in sorted(indices):
        item = story.items[i]
        try:
            photos[i] = sticker(item.photo, net, item.category)
        except (OSError, Image.DecompressionBombError) as exc:
            raise ApiError(40001, f"无法读取「{item.name}」的照片，请更换图片再试") from exc
    film = Film(360 if sheet else width, story, photos)
    if sheet:
        page = Image.new("RGB", (1080, 1440))
        for j, t in enumerate([1.2, 2.53, 4.6, 6.1, 7.7, 11.1, 13.9, 16.3, 18.1, 19.9, 22, 25]):
            frame = Image.frombytes("RGBA", (360, 640), film.frame(t).tobytes(), "raw",
                                    film.pixel_format.upper()).resize((270, 480), Image.Resampling.LANCZOS)
            page.paste(frame, (j%4*270, j//4*480))
        page.save(dest, quality=93)
        return
    from .score import score
    with TemporaryDirectory() as tmp:
        wav = Path(tmp)/"music.wav"
        score(wav, DURATION)
        cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", "-f", "rawvideo",
               "-pix_fmt", film.pixel_format, "-s", f"{width}x{width*16//9}", "-r", str(FPS),
               "-i", "pipe:0", "-i", str(wav), "-c:v", "libx264", "-preset", "veryfast",
               "-threads", "4", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "aac",
               "-b:a", "160k", "-movflags", "+faststart", str(dest)]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as enc:
            for j in range(FPS*DURATION):
                enc.stdin.write(film.frame(j/FPS))
            enc.stdin.close()
            if enc.wait():
                raise RuntimeError("视频编码失败")
