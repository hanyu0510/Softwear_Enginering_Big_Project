"""Authenticated one-to-one messages, explicit reads and private images."""
import io
import warnings
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import Response
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import Field, StringConstraints, model_validator

from app.core.database import transaction
from app.core.errors import ApiError, success
from app.core.security import iso_time, new_id
from app.modules.account.dependencies import current_user, get_connection
from app.modules.account.router import require_write_user
from app.modules.account.schemas import StrictBody
from app.modules.account.service import user_view
from app.modules.community.service import _visibility_sql

router = APIRouter(prefix='/api/v1/messages', tags=['私信'])
Identifier = Annotated[str, StringConstraints(strict=True, min_length=1, max_length=128, pattern=r'^[A-Za-z0-9_-]+$')]


class OpenBody(StrictBody):
    userId: Identifier


class SendBody(StrictBody):
    clientId: Identifier
    kind: Literal['text', 'image', 'post']
    text: Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=2000)] | None = None
    imageId: Identifier | None = None
    postId: Identifier | None = None

    @model_validator(mode='after')
    def payload(self):
        fields = {'text': self.text, 'image': self.imageId, 'post': self.postId}
        if fields[self.kind] is None or sum(v is not None for v in fields.values()) != 1:
            raise ValueError('仅提交消息类型对应的一个字段')
        return self


class ReadBody(StrictBody):
    ids: list[Identifier] = Field(min_length=1, max_length=100)


def conversation(conn, cid, uid):
    row = conn.execute('SELECT * FROM dm_conversations WHERE id=? AND (user_a=? OR user_b=?)', (cid,uid,uid)).fetchone()
    if not row:
        raise ApiError(40401, '会话不存在或不可见', 404)
    return row


def peer_id(row, uid):
    return row['user_b'] if row['user_a'] == uid else row['user_a']


def block_state(conn, uid, peer):
    return (bool(conn.execute('SELECT 1 FROM dm_blocks WHERE user_id=? AND target_id=?', (uid,peer)).fetchone()),
            bool(conn.execute('SELECT 1 FROM dm_blocks WHERE user_id=? AND target_id=?', (peer,uid)).fetchone()))


def may_send(conn, row, uid):
    peer = peer_id(row, uid)
    other = conn.execute('SELECT status FROM users WHERE id=?', (peer,)).fetchone()
    if not other or other['status'] != 'active':
        raise ApiError(40301, '对方账号暂不可接收私信', 403)
    if any(block_state(conn, uid, peer)):
        raise ApiError(40301, '已屏蔽或被对方屏蔽，无法发送私信', 403)


def public_post(conn, pid):
    # 私信分享仅支持公开帖；历史卡片和新分享均使用同一检查。
    # viewer=None 复用社区公开权限，不因发送者是作者或互关而放宽。
    # 标题、封面和权限在同一 SQL 快照内读取。
    post = conn.execute(
        """SELECT p.id,p.title,
           (SELECT COALESCE(NULLIF(i.thumb_url,''),i.url)
            FROM post_images i WHERE i.post_id=p.id ORDER BY i.sort_order LIMIT 1) AS cover
           FROM posts p JOIN users u ON u.id=p.user_id
           WHERE p.id=:pid AND p.status='normal' AND u.status='active' AND """
        + _visibility_sql(), {"pid": pid, "viewer": None},
    ).fetchone()
    return dict(post) if post else None


def message_view(conn, row):
    data = {k: row[k] for k in ('id','seq','sender_id','client_id','kind','text','image_id','post_id','created_at')}
    # No read receipts exposed to the sender.
    data['post'] = public_post(conn, row['post_id']) if row['kind'] == 'post' else None
    return data


def unread_count(conn, uid, cid=None):
    sql = 'SELECT COUNT(*) FROM dm_messages m JOIN dm_conversations c ON c.id=m.conversation_id WHERE (c.user_a=? OR c.user_b=?) AND m.sender_id<>? AND m.read_at IS NULL'
    values = [uid,uid,uid]
    if cid:
        sql += ' AND c.id=?'
        values.append(cid)
    return conn.execute(sql, values).fetchone()[0]


def conversation_view(conn, row, uid):
    peer = peer_id(row, uid)
    other = conn.execute('SELECT * FROM users WHERE id=?', (peer,)).fetchone()
    latest = conn.execute('SELECT * FROM dm_messages WHERE conversation_id=? ORDER BY seq DESC LIMIT 1', (row['id'],)).fetchone()
    mine = conn.execute('SELECT 1 FROM dm_messages WHERE conversation_id=? AND sender_id=? LIMIT 1', (row['id'],uid)).fetchone()
    blocked, blocked_by = block_state(conn, uid, peer)
    return {'id': row['id'], 'peer': user_view(other, private=False), 'accepted': bool(row['accepted']),
            'blocked': blocked, 'blockedByPeer': blocked_by, 'peerActive': other['status'] == 'active',
            'canSendText': not (blocked or blocked_by) and other['status'] == 'active' and (bool(row['accepted']) or not mine),
            'latest': message_view(conn,latest) if latest else None, 'unreadCount': unread_count(conn, uid, row['id'])}


@router.post('/conversations')
def open_conversation(body: OpenBody, request: Request, conn=Depends(get_connection), user=Depends(current_user)):
    with transaction(conn):
        user = require_write_user(conn, request)
        if body.userId == user['id']:
            raise ApiError(40001, '不能给自己发送私信')
        peer = conn.execute("SELECT id FROM users WHERE id=? AND status='active'", (body.userId,)).fetchone()
        if not peer:
            raise ApiError(40401, '用户不存在或不可用', 404)
        a,b = sorted((user['id'],body.userId))
        existing = conn.execute('SELECT * FROM dm_conversations WHERE user_a=? AND user_b=?', (a,b)).fetchone()
        if not existing:
            if conn.execute('SELECT COUNT(*) FROM dm_conversations WHERE user_a=? OR user_b=?', (user['id'],user['id'])).fetchone()[0] >= 1000:
                raise ApiError(42901, '会话数量已达上限', 429)
            conn.execute('INSERT INTO dm_conversations(id,user_a,user_b,created_at) VALUES(?,?,?,?)', (new_id('dm'),a,b,iso_time(request.app.state.clock())))
            existing = conn.execute('SELECT * FROM dm_conversations WHERE user_a=? AND user_b=?', (a,b)).fetchone()
        result = conversation_view(conn,existing,user['id'])
    return success(result)


@router.get('/conversations')
def list_conversations(page: int = Query(1,ge=1), pageSize: int = Query(20,ge=1,le=100), conn=Depends(get_connection), user=Depends(current_user)):
    conn.execute('BEGIN')
    try:
        rows = conn.execute('SELECT c.* FROM dm_conversations c WHERE (user_a=? OR user_b=?) AND EXISTS(SELECT 1 FROM dm_messages WHERE conversation_id=c.id) ORDER BY (SELECT MAX(seq) FROM dm_messages WHERE conversation_id=c.id) DESC LIMIT ? OFFSET ?', (user['id'],user['id'],pageSize,(page-1)*pageSize)).fetchall()
        total = conn.execute('SELECT COUNT(*) FROM dm_conversations c WHERE (user_a=? OR user_b=?) AND EXISTS(SELECT 1 FROM dm_messages WHERE conversation_id=c.id)', (user['id'],user['id'])).fetchone()[0]
        result = {'list':[conversation_view(conn,r,user['id']) for r in rows], 'total':total,'page':page,'pageSize':pageSize,'unreadCount':unread_count(conn,user['id'])}
    finally:
        conn.rollback()
    return success(result)


@router.get('/conversations/{cid}')
def detail(cid: str, conn=Depends(get_connection), user=Depends(current_user)):
    return success(conversation_view(conn,conversation(conn,cid,user['id']),user['id']))


@router.get('/conversations/{cid}/messages')
def list_messages(cid: str, beforeSeq: int | None = Query(None,ge=1), afterSeq: int | None = Query(None,ge=0), pageSize: int = Query(30,ge=1,le=100), conn=Depends(get_connection), user=Depends(current_user)):
    conversation(conn,cid,user['id'])
    if beforeSeq is not None and afterSeq is not None:
        raise ApiError(40001, '不能同时指定前后游标')
    sql, args = 'SELECT * FROM dm_messages WHERE conversation_id=?', [cid]
    if beforeSeq is not None:
        sql += ' AND seq<?'; args.append(beforeSeq)
    if afterSeq is not None:
        sql += ' AND seq>?'; args.append(afterSeq)
    sql += ' ORDER BY seq ' + ('ASC' if afterSeq is not None else 'DESC') + ' LIMIT ?'
    rows = conn.execute(sql, [*args,pageSize+1]).fetchall()
    has_more = len(rows)>pageSize
    rows = rows[:pageSize]
    if afterSeq is None:
        rows = list(reversed(rows))
    return success({'list':[message_view(conn,r) for r in rows], 'hasMore':has_more})


@router.post('/conversations/{cid}/messages')
def send_message(cid: str, body: SendBody, request: Request, conn=Depends(get_connection), user=Depends(current_user)):
    with transaction(conn):
        user = require_write_user(conn,request)
        row = conversation(conn,cid,user['id'])
        old = conn.execute('SELECT * FROM dm_messages WHERE sender_id=? AND client_id=?', (user['id'],body.clientId)).fetchone()
        if old:
            if (old['conversation_id'],old['kind'],old['text'],old['image_id'],old['post_id']) != (cid,body.kind,body.text,body.imageId,body.postId):
                raise ApiError(40901, '重试标识已用于其他消息', 409)
            return success(message_view(conn,old))
        may_send(conn,row,user['id'])
        if not row['accepted']:
            if body.kind != 'text':
                raise ApiError(40301, '对方回复后才能发送图片和帖子', 403)
            if conn.execute('SELECT 1 FROM dm_messages WHERE conversation_id=? AND sender_id=?', (cid,user['id'])).fetchone():
                raise ApiError(40301, '对方回复前只能发送一条文字', 403)
        now = request.app.state.clock()
        if conn.execute('SELECT COUNT(*) FROM dm_messages WHERE sender_id=? AND created_ts>?', (user['id'],now-60)).fetchone()[0] >= 30:
            raise ApiError(42901, '发送过于频繁，请稍后再试', 429)
        if body.kind == 'image' and not conn.execute('SELECT 1 FROM dm_images WHERE id=? AND user_id=? AND conversation_id=?', (body.imageId,user['id'],cid)).fetchone():
            raise ApiError(40401, '图片不存在或不可用', 404)
        if body.kind == 'post' and not public_post(conn,body.postId):
            raise ApiError(40401, '帖子不存在或不可见', 404)
        if not row['accepted'] and conn.execute('SELECT 1 FROM dm_messages WHERE conversation_id=? AND sender_id<>?', (cid,user['id'])).fetchone():
            conn.execute('UPDATE dm_conversations SET accepted=1 WHERE id=?', (cid,))
        mid = new_id('msg')
        conn.execute('INSERT INTO dm_messages(id,conversation_id,sender_id,client_id,kind,text,image_id,post_id,created_at,created_ts) VALUES(?,?,?,?,?,?,?,?,?,?)', (mid,cid,user['id'],body.clientId,body.kind,body.text,body.imageId,body.postId,iso_time(now),now))
        result = message_view(conn,conn.execute('SELECT * FROM dm_messages WHERE id=?', (mid,)).fetchone())
    return success(result)


@router.put('/conversations/{cid}/read')
def mark_read(cid: str, body: ReadBody, request: Request, conn=Depends(get_connection), user=Depends(current_user)):
    with transaction(conn):
        user = require_write_user(conn,request)
        conversation(conn,cid,user['id'])
        ids = list(dict.fromkeys(body.ids)); marks = ','.join('?' for _ in ids)
        if conn.execute(f'SELECT COUNT(*) FROM dm_messages WHERE conversation_id=? AND id IN ({marks})', [cid,*ids]).fetchone()[0] != len(ids):
            raise ApiError(40401, '消息不存在或不可见', 404)
        count = conn.execute(f'UPDATE dm_messages SET read_at=? WHERE conversation_id=? AND sender_id<>? AND read_at IS NULL AND id IN ({marks})', [iso_time(request.app.state.clock()),cid,user['id'],*ids]).rowcount
        result = {'updatedCount':count,'unreadCount':unread_count(conn,user['id'],cid)}
    return success(result)


@router.put('/blocks/{uid}')
def block(uid: str, request: Request, conn=Depends(get_connection), user=Depends(current_user)):
    with transaction(conn):
        user = require_write_user(conn,request)
        if uid == user['id'] or not conn.execute('SELECT 1 FROM users WHERE id=?', (uid,)).fetchone():
            raise ApiError(40001, '屏蔽对象无效')
        conn.execute('INSERT OR IGNORE INTO dm_blocks(user_id,target_id) VALUES(?,?)', (user['id'],uid))
    return success()


@router.delete('/blocks/{uid}')
def unblock(uid: str, request: Request, conn=Depends(get_connection), user=Depends(current_user)):
    with transaction(conn):
        user = require_write_user(conn,request)
        conn.execute('DELETE FROM dm_blocks WHERE user_id=? AND target_id=?', (user['id'],uid))
    return success()


@router.post('/conversations/{cid}/images')
def upload_image(cid: str, request: Request, file: UploadFile = File(...), conn=Depends(get_connection), user=Depends(current_user)):
    # Authorization is checked again after decoding, before persisting any bytes.
    row = conversation(conn,cid,user['id']); may_send(conn,row,user['id'])
    if not row['accepted']:
        raise ApiError(40301, '对方回复后才能发送图片', 403)
    raw = file.file.read(5*1024*1024+1)
    if len(raw)>5*1024*1024:
        raise ApiError(41301, '图片不能超过5MB', 413)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error',Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as image:
                if image.width*image.height>20_000_000:
                    raise ValueError('too large')
                image = ImageOps.exif_transpose(image)
                image.thumbnail((2048,2048))
                out=io.BytesIO()
                image.convert('RGB').save(out,format='WEBP',quality=85)
    except (UnidentifiedImageError,OSError,ValueError,Image.DecompressionBombError,Image.DecompressionBombWarning):
        raise ApiError(40001, '请选择有效图片，像素不能超过2000万')
    target = None
    try:
        with transaction(conn):
            user=require_write_user(conn,request)
            row=conversation(conn,cid,user['id']); may_send(conn,row,user['id'])
            if not row['accepted']:
                raise ApiError(40301,'对方回复后才能发送图片',403)
            now=request.app.state.clock()
            if conn.execute('SELECT COUNT(*) FROM dm_images WHERE user_id=? AND created_at>?', (user['id'],now-3600)).fetchone()[0]>=60:
                raise ApiError(42901,'图片上传过于频繁',429)
            iid=new_id('dmi')
            directory=private_directory(request); directory.mkdir(parents=True,exist_ok=True)
            target=directory/(iid+'.webp')
            target.write_bytes(out.getvalue())
            conn.execute('INSERT INTO dm_images VALUES(?,?,?,?)', (iid,cid,user['id'],now))
    except Exception:
        if target: target.unlink(missing_ok=True)
        raise
    return success({'imageId':iid})


def private_directory(request):
    # Sibling of the configured database, never the publicly served uploads folder.
    return request.app.state.settings.database_path.parent / 'private-messages'


@router.get('/images/{iid}')
def image(iid: str, request: Request, conn=Depends(get_connection), user=Depends(current_user)):
    row=conn.execute('SELECT * FROM dm_images WHERE id=?', (iid,)).fetchone()
    if not row:
        raise ApiError(40401,'图片不存在或不可见',404)
    conversation(conn,row['conversation_id'],user['id'])
    if row['user_id']!=user['id'] and not conn.execute('SELECT 1 FROM dm_messages WHERE image_id=?', (iid,)).fetchone():
        raise ApiError(40401,'图片尚未发送',404)
    path=private_directory(request)/(row['id']+'.webp')
    if not path.is_file():
        raise ApiError(40401,'图片不存在',404)
    return Response(path.read_bytes(),media_type='image/webp',headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})
