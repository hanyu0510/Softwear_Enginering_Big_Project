"""Publish a separate, metadata-free avatar without exposing wardrobe media."""
from io import BytesIO
from pathlib import Path
import re
from uuid import uuid4

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.errors import ApiError

PREFIX = '/api/v1/users/'
SAFE_USER = re.compile(r'^[A-Za-z0-9_-]{1,64}$')
SAFE_VERSION = re.compile(r'^[0-9a-f]{32}$')
TYPES = {'JPEG': 'image/jpeg', 'PNG': 'image/png', 'WEBP': 'image/webp'}
MAX_PIXELS = 16_000_000


def avatar_url(user_id, version):
    return f'{PREFIX}{user_id}/avatar/{version}'


class SQLiteUploadsGateway:
    def __init__(self, upload_dir, max_image_bytes):
        self.upload_dir = Path(upload_dir).resolve()
        self.avatar_dir = self.upload_dir.parent / 'account_avatars'
        self.max_image_bytes = max_image_bytes

    def _path(self, user_id, version):
        if not SAFE_USER.fullmatch(user_id) or not SAFE_VERSION.fullmatch(version):
            raise ApiError(40401, '头像不存在或不可用', 404)
        root = self.avatar_dir.resolve()
        path = (root / user_id / f'{version}.jpg').resolve()
        if not path.is_relative_to(root):
            raise ApiError(40401, '头像不存在或不可用', 404)
        return path

    def resolve_avatar(self, conn, *, user_id, file_id):
        if not SAFE_USER.fullmatch(user_id):
            raise ApiError(40401, '文件不存在或不可用', 404)
        record = conn.execute(
            'SELECT owner_id,mime_type,stored_path FROM uploaded_files WHERE id=? AND owner_id=?',
            (file_id, user_id),
        ).fetchone()
        if record is None:
            raise ApiError(40401, '文件不存在或不可用', 404)
        source = Path(record['stored_path']).resolve()
        owner_root = (self.upload_dir / user_id).resolve()
        if not owner_root.is_relative_to(self.upload_dir) or not source.is_relative_to(owner_root) or not source.is_file():
            raise ApiError(40401, '文件不存在或不可用', 404)
        if record['mime_type'] not in TYPES.values():
            raise ApiError(40001, '头像仅支持 JPEG、PNG、WEBP 图片', 400)
        # Bounded read and independent decode, even for stale/tampered upload records.
        with source.open('rb') as stream:
            content = stream.read(self.max_image_bytes + 1)
        if len(content) > self.max_image_bytes:
            raise ApiError(40001, '头像文件超过上传大小限制', 400)
        try:
            with Image.open(BytesIO(content)) as image:
                if TYPES.get(image.format) != record['mime_type'] or image.width * image.height > MAX_PIXELS:
                    raise ApiError(40001, '头像图片类型或尺寸不符合要求', 400)
                image.load()
                oriented = ImageOps.exif_transpose(image)
                oriented.thumbnail((512, 512))
                rgba = oriented.convert('RGBA')
                # A new RGB image discards source EXIF and other metadata.
                result = Image.new('RGB', rgba.size, 'white')
                result.paste(rgba, mask=rgba.getchannel('A'))
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
            raise ApiError(40001, '头像不是有效图片', 400) from exc
        version = uuid4().hex
        path = self._path(user_id, version)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open('xb') as output:
                result.save(output, format='JPEG', quality=85, optimize=True)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return avatar_url(user_id, version)

    def discard_uncommitted(self, conn, *, user_id, url):
        version = url.rsplit('/', 1)[-1]
        if url != avatar_url(user_id, version):
            return
        current = conn.execute('SELECT avatar_url FROM users WHERE id=?', (user_id,)).fetchone()
        if current is None or current['avatar_url'] != url:
            self._path(user_id, version).unlink(missing_ok=True)

    def public_avatar_path(self, conn, *, user_id, version):
        path = self._path(user_id, version)
        current = conn.execute('SELECT avatar_url FROM users WHERE id=?', (user_id,)).fetchone()
        if current is None or current['avatar_url'] != avatar_url(user_id, version) or not path.is_file():
            raise ApiError(40401, '头像不存在或不可用', 404)
        return path
