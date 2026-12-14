# 2026-12-13 账号最后一周接口更新

注册/找回/换邮箱现要求对应邮箱验证码；SMTP与密钥按 `ACCOUNT_FINAL_WEEK.md` 本机配置，旧账号仍可登录。补齐封禁登录与会话状态校验、隐私三开关及公开名单权限、通知批量/全部已读。完整请求、错误码和前端接入顺序见 [ACCOUNT_FINAL_WEEK.md](ACCOUNT_FINAL_WEEK.md)，以该文档与根开发对齐文档最新约定为准。

## 通知定位与已读规则增补（2026-12-13）

GET /notifications新增可空comment_id，复用社区comment:/reply:事件编号；GET /posts/:id/comments新增可选commentId，计算当前可见目标页，失败回退不泄露内容。正式前端包含跨页滚动高亮和进入通知页自动read-all，不再逐条手动标记。查询、回退、事务和测试说明见 [NOTIFICATION_COMMENT_TARGET.md](NOTIFICATION_COMMENT_TARGET.md)。验证码/隐私等其他前端页面仍由相应负责人接入。

# 2026-11-26 公共后端合并状态

- 单一 FastAPI 入口 `app.main:app`，默认公共 SQLite `DATABASE_URL`，不再另建账号数据库。
- 账号配置移到 `app.modules.account.settings`；公共 `Settings/get_settings` 保留给衣橱和社区。
- `core.auth` 与社区请求鉴权已使用真实账号会话；关注兼容 PUT/POST/DELETE，只有账号写实现维护计数。
- 旧社区 users/notifications 用非破坏性补列兼容；旧作者没有登录凭据，不能凭默认密码登录。
- 头像关联、我的帖子/点赞/收藏列表、颜色白名单仍按下方适配器说明交接。
- 下方独立演示包说明是初版记录；其中“尚未接入公共应用/独立数据库”的部分已由本节更新。

---

# 团队工程接入说明

## 1. 一个应用、一个数据库

本包create_app是本机运行入口；迁入团队已有FastAPI时，导入account.router并注册到现有应用，不要另起服务器。
账号路由prefix已经包含/api/v1，注册时不要再次叠加同样前缀。
将Settings、Database、异常响应、CORS/Origin检查合并到团队公共层；如果已有SQLAlchemy/Alembic，按现有模型和事务接口迁移本包SQL，不能并排保留另一套users和会话数据库。
docs/schema.sql展示本包的实际账号字段；notifications.event_key用于业务事件重试去重，是需要和数据库同学确认的新物理字段。
这里只交付SQLite运行适配；不是在不知道团队数据库时擅自决定最终数据库。

## 2. 可信当前用户

```python
from fastapi import Depends
from app.modules.account.dependencies import current_user

@router.get('/example')
def example(user=Depends(current_user)):
    user_id = user['id']
    # 所有本人资源查询使用这个ID，不接受前端自填userId替代。
```

此依赖使用同一请求的公共数据库连接，校验access token的哈希、有效期和会话撤销状态。
业务写入如果需要与登录失效原子协调，应在同一写事务内重新校验；参考PATCH /me。

## 3. 社区帖子列表

运行应用默认CommunityNotConnected返回明确错误。社区提供一个实现list_posts的对象：

```python
class CommunityAdapter:
    def list_posts(self, conn, *, user_id, kind, page, page_size):
        # 使用团队真实查询，kind只能为posts/likes/favorites。
        # posts=本人发布；likes=本人点赞；favorites=本人收藏的帖子。
        # 过滤已删除、不可见资源，total按可见记录统计；稳定倒序分页。
        # 每条卡片字段与5.4信息流一致；不把心愿单品混进favorites。
        return community_service.query_my_posts(conn, user_id, kind, page, page_size)
```

示例中的community_service是交接占位名称，不存在于本包；请替换为社区实际方法，不是可直接运行的社区实现。
返回结构必须是 {list:[帖子卡片...], total:整数, page:整数, pageSize:整数}。
账号只提供三条列表入口，不实现帖子发布、点赞/收藏写入或第二套社区数据表。

## 4. 头像文件查询

```python
class UploadsAdapter:
    def resolve_avatar(self, conn, *, user_id, file_id):
        # 从已有上传记录查找文件；检查存在、未删除、属于user_id、类型为允许的图片。
        # 返回能供公开头像展示的URL；不能暴露私人衣物原图的可猜地址。
        return upload_service.resolve_owned_avatar_url(conn, user_id, file_id)
```

upload_service同样需要替换成上传模块的真实方法。文件不存在或不可归本人使用时抛ApiError(40401,...,404)，类型不合规抛ApiError(40001,...)，查询服务故障不能伪装为保存成功。
头像解析发生在资料写事务内；适配器不要自行提交账号事务。若媒体处理耗时，先在上传阶段完成缩略/公开头像转换，这里只做关联查询。

本机工厂注入方式：

```python
from app.main import create_app
from app.modules.account.integrations import Integrations

# 准备好实际的两个Adapter之后再注入。
app = create_app(integrations=Integrations(community=CommunityAdapter(), uploads=UploadsAdapter()))
```

## 5. 社区创建通知

```python
from app.modules.account.service import create_notification

# 在真实点赞/评论写入成功的同一业务事务中调用：
create_notification(
    conn,
    receiver_id=post_author_id,
    sender_id=current_user_id,
    kind='like',
    target_type='post',
    target_id=post_id,
    event_key=actual_like_event_id,
    now=now_timestamp,
)
```

只在关系真实新增时调用；event_key对应一次事件，失败重试复用它。取消后重新点赞是新事件，不应永远按“用户＋帖子”去重通知。
函数不自行提交事务，不给自己发通知，相同event_key不会重复写入。
通知目标被删后的跳转由前端调用目标详情时显示不可用，账号模块不冒充社区判断目标是否存在。

### 5.1 收藏与回复通知类型（2026-12-09）

账号支持 `like/comment/follow/bookmark/reply` 五种类型，统一字典由 `/dict` 返回（bookmark=收藏、reply=回复）。社区当前 set_bookmark 与 add_comment 已调用同一个账号通知函数：收藏通知帖子作者，回复通知被回复评论作者，顶层评论仍用 comment 通知帖子作者。

两类新通知均沿用 target_type=post、target_id=所属帖子ID，复用 GET /notifications、unreadCount、PUT /notifications/:id/read。自己操作自己不通知，同一 event_key 不重复写，调用方持有事务。重复收藏不通知；取消不撤回历史通知，取消后重收藏为新事件。

Database 初始化时会扩展旧 notifications.type IN (...) 约束，保留行、已读状态、时间、event_key、附加列、显式索引和触发器；无类型 CHECK 的公共表不重建。迁移失败事务回滚，重复启动不反复迁移。不要删库处理类型不兼容。

独立社区演示库若没有 event_key 列，账号通知函数明确抛出 ValueError，由社区现有 _notify 兼容分支接管；正式公共应用会在启动时补齐该列，不在事件事务内临时改表。

此前社区兼容跳过的事件不补发，只对升级后新发生的真实收藏/回复生成新通知。前端现有通知页按字典取名称，刷新应用取得新字典后统一联调。参考结构见 docs/schema.sql，测试见 tests/test_account_notification_types.py。

## 6. 推荐读取偏好

```python
from app.modules.account.service import read_preferences
preferences = read_preferences(conn, user_id)
```

没有设置时固定返回styles=[]、avoid_colors=[]、notes=''。推荐负责人决定如何应用这些约束，不在账号侧另写推荐逻辑。

## 7. 环境与文档同步

- 账号固定采用随机access/refresh，不是JWT；前端不要尝试解码token。
- 登录/刷新/退出/修改密码响应包含或清除Cookie，跨域前端必须credentials:include。
- 正式前端使用原文档的JSON外层和错误码；schema中的额外字段拒绝，不能靠传userId修改别人的资料。
- /dict默认没有颜色白名单；衣橱/推荐确认后统一配置ACCOUNT_COLOR_NAMES，当前不是账号自定颜色集合。
- /config目前返回accountEnabled、myPostListsEnabled、avatarUpdateEnabled、colorPreferencesEnabled四项。它们是本轮实现的配置键，应告知前端统一采用。
- /me/liked-posts和/me/bookmarked-posts未注册；社区若决定保留别名，直接接三条列表相同方法，不能另写查询。
- 日志不应记录请求密码、Authorization或原始refresh Cookie；requestId用于排查。

## 消息增量（2026-12-13）

最新通知分类、按页/目标已读和私信契约以 [MESSAGES_AND_NOTIFICATIONS.md](MESSAGES_AND_NOTIFICATIONS.md) 为准，取代早期进入通知页自动全部已读的方案。私信图片需要Bearer读取，不能直接作为公开URL使用。新表自动升级，保留现有数据；使用原本的DATABASE_URL与.env。

### 当前提交边界

后端账号/通知/私信能力和后端测试已完成，用户Windows回归311项通过。参考前端及浏览器专项脚本已撤回，前端负责人自行接入，测试负责人独立验收。交接清单见 [ACCOUNT_BACKEND_HANDOFF.md](ACCOUNT_BACKEND_HANDOFF.md)。

## 2026-12-14 密码与输入提示

普通用户新密码策略已统一，GET /auth/config新增passwordPolicy；既有emailVerificationRequired不变。详见 [ACCOUNT_INPUT_RULES.md](ACCOUNT_INPUT_RULES.md)。前端实时绿色勾选、确认密码、小眼睛和错误位置由前端同学接入。旧密码登录/原密码验证不套新规则；不改变管理员密码、通知或私信契约，无表结构变更。
