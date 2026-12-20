"""公开名单先检查隐私权限，私有名单和公开数量不受开关影响。"""
from app.core.errors import ApiError
from app.modules.account.service import user_view

KEYS = ('following_public', 'followers_public', 'favorites_public', 'likes_public')


def read_privacy(conn, user_id):
    row = conn.execute('SELECT * FROM account_privacy_settings WHERE user_id=?', (user_id,)).fetchone()
    return {key: bool(row[key]) if row else False for key in KEYS}


def check_visibility(conn, user_id, viewer_id, kind):
    if conn.execute('SELECT 1 FROM users WHERE id=?', (user_id,)).fetchone() is None:
        raise ApiError(40401, '用户不存在', 404)
    if viewer_id != user_id and not read_privacy(conn, user_id)[kind+'_public']:
        raise ApiError(40301, '对方未公开该列表', 403)


def read_follow_list(conn, *, user_id, viewer_id, kind, page, page_size):
    owner, target = ('follower_id', 'followee_id') if kind == 'following' else ('followee_id', 'follower_id')
    total = conn.execute(f'SELECT COUNT(*) FROM follows WHERE {owner}=?', (user_id,)).fetchone()[0]
    rows = conn.execute(f'SELECT u.* FROM follows f JOIN users u ON u.id=f.{target} WHERE f.{owner}=? ORDER BY f.created_at DESC,u.id DESC LIMIT ? OFFSET ?', (user_id, page_size, (page-1)*page_size)).fetchall()
    result = []
    for row in rows:
        item = user_view(row, private=False)
        item['is_following'] = bool(viewer_id and conn.execute('SELECT 1 FROM follows WHERE follower_id=? AND followee_id=?', (viewer_id, row['id'])).fetchone())
        result.append(item)
    return {'list': result, 'total': total, 'page': page, 'pageSize': page_size}
