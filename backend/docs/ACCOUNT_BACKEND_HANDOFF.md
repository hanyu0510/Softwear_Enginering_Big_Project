# 账号、互动通知与私信后端交接

更新时间：2026-12-14。当前状态：后端实现与自动化回归完成；前端参考改动已撤回，正式页面待前端负责人接入，独立验收由测试负责人安排。全部路径前缀为 `/api/v1`，返回沿用 `{code,message,data,requestId}`。

## 后端能力

| 模块 | 已交付能力 | 详细契约 |
| --- | --- | --- |
| 账号 | 邮箱验证码注册、登录/刷新/退出、原密码改密、邮箱验证码找回密码、资料和头像、名单及帖子/点赞/收藏查询 | ACCOUNT_FINAL_WEEK.md、ACCOUNT_WEEK3.md |
| 邮箱与隐私 | SMTP真实验证码、换邮箱原密码与新邮箱验证、用途/有效期/单次消费/限流、关注/粉丝/收藏/点赞隐私开关、封禁登录和会话控制 | ACCOUNT_FINAL_WEEK.md |
| 互动通知 | 点赞与收藏合并分类、关注分类、评论与回复分类，分页、分类未读数、单条/指定ID批量/显式全部已读 | MESSAGES_AND_NOTIFICATIONS.md |
| 评论目标 | 返回comment_id，计算目标评论或新回复所在可见页，删除/下架/跨帖目标安全回退 | NOTIFICATION_COMMENT_TARGET.md |
| 私信 | 双方唯一会话、文字、私有图片、分享帖子、最新消息/排序、历史分页/增量查询、会话及总未读、明确ID已读、屏蔽/解除、首条限制和发送去重 | MESSAGES_AND_NOTIFICATIONS.md |

## 2026-12-14 输入规则增量

普通用户的新密码为8～128字符，须含大写、小写和数字且无空白，允许符号。后端按字段返回具体未满足项，旧密码登录保持兼容；匿名/auth/config返回passwordPolicy供前端逐项检查。绿色勾选、确认密码、小眼睛及表单反馈由前端同学实现，详见 ACCOUNT_INPUT_RULES.md。本轮不修改frontend/。上轮Windows311项结果保留为历史；本轮工作区完整后端回归342项通过，1个既有弃用警告（235.14秒），尚待用户Windows应用后验证。

## 前端最小接入清单

1. 保留原前端所有权，消息入口和页面路由由前端负责人决定；本轮没有待合并的frontend/代码。
2. `GET /notifications?group=likes|follows|comments`：likes为点赞+收藏，comments为评论+回复。不传group兼容原查询。`unreadCounts`为三类未读，顶层`unreadCount`为互动通知未读总数。
3. 首页读取不写已读。赞/收藏/关注当前页展示成功后，向`PUT /notifications/read`提交本页未读ids；评论/回复点击目标且内容成功加载后，向`PUT /notifications/{id}/read`提交单条。失败/未加载不读历史页。
4. 显式“互动通知全部已读”调用`PUT /notifications/read-all`，不影响私信，新来的通知另计。
5. 评论/回复根据通知comment_id请求`GET /posts/{postId}/comments?commentId=...`，使用响应page及targetFound定位；滚动/高亮和不可见提示由前端实现。旧null目标保留评论区跳转。
6. 用户主页通过`POST /messages/conversations {userId}`发起会话，复用返回id。`GET /messages/conversations`列出会话；只含发生过消息的会话，按最新消息排序。
7. 会话条目的`unreadCount`用于单行红色角标，顶层`unreadCount`为全部私信未读。总消息角标可相加“互动通知总未读+私信总未读”，不要把分类数重复相加。
8. 首次`GET /messages/conversations/{id}/messages`取最新30条，beforeSeq向旧加载、afterSeq增量拉新，二者不同时传。建议聊天3秒/会话与角标8秒可见时轮询，页面离开取消请求和计时；后端没有推送服务。
9. `POST /messages/conversations/{id}/messages`只交付kind对应的text、imageId或postId一个字段。clientId在首次发送时生成一次，结果未知时重试复用原clientId；不要每次重试生成新标识。
10. 对方回复前仅一条文字；对方首次文字回复后开放继续聊天、图片、帖子。读取会话accepted/canSendText等状态控制操作，但服务端仍独立校验。
11. 图片先传`POST /messages/conversations/{id}/images`，再发image消息。图片二进制必须经`GET /messages/images/{imageId}`携带Bearer获取，再用Blob URL显示；不能把私信图片放入公开上传，也不能把token放URL。组件释放时撤销Blob URL。
12. 消息加载并展示后，`PUT /messages/conversations/{id}/read {ids}`只提交这批对方消息；图片需成功加载。未加载历史和后来新消息不清除。后端无法知道页面展示时机，需要前端调用。
13. 用`PUT/DELETE /messages/blocks/{userId}`屏蔽/解除。任意一方屏蔽都禁止双向新增发送，历史可读；只能解除本人的屏蔽。
14. 40301也可能表示私信首条限制、屏蔽等业务规则，不要将所有40301一律当封禁退出。40101按已有共享刷新机制；明确封禁状态才清理身份并提示。

不做群聊、@、语音、通话、文件、撤回、在线状态、对方已读回执和删除会话。

## 数据与部署

复用当前SQLite和统一账号认证。启动增量增加表和列，不清数据，不要求重新执行全量schema.sql。参考SQL已同步。保留现有.env，不提交真实SMTP授权码、随机密钥、token或数据库。

私信图片在当前数据库同目录的private-messages中，备份须与数据库一起保存。正常有原数据的项目使用backend/run.py和原DATABASE_URL。独立classroom启动脚本使用专用演示库，不能用它替代原库验收；课堂账号兼容修复独立保留。

## 验证记录

| 验证 | 结果和边界 |
| --- | --- |
| 用户Windows最终全量后端回归 | **311 passed, 1 warning in 275.42s (0:04:35)**；排除test_debug_ui_e2e.py |
| 警告 | 既有Starlette/AnyIO DeprecationWarning，没有测试失败 |
| 用户本机实际邮件与账号 | 139真实投递、验证码注册、忘记密码重置成功；旧密码拒绝、新密码登录通过 |
| 前端撤回与数据 | 用户确认前端恢复、原账号/帖子/衣橱/点赞/收藏等数据正常 |
| 历史参考实现验证 | 工作区306项后端回归、17项参考前端浏览器测试和隔离临时库双账号联调通过；参考前端及其测试已撤回，不作为当前正式前端验收证据 |
| 待完成 | 前端正式接入；测试负责人独立接口验收及接入后的端到端验收 |

后端回归命令（在backend目录）：

```bat
.venv\Scripts\python.exe -m pytest tests --ignore=tests/test_debug_ui_e2e.py -q -o addopts="" --tb=short
```

## 测试负责人验收清单

开发者已做接口和自动化自测，以下是独立验收建议，可先用Swagger验接口，正式页面完成后再复验交互。

- 两账号首条/回复限制，图片/帖子分享开放时机；不允许给自己发私信。
- 分页、拉新排序、失败结果未知重试不重复建消息，会话最新摘要和时间更新。
- 私信列表不清未读，加载已展示ID才读；历史分页、新到消息和加载失败保持未读。自身发送不计未读。
- 第三账号和未登录者不能读取会话、消息及私信图片；不能附加他人的图片或其他会话图片。
- 屏蔽阻止双向新增发送、解除恢复、封禁不能收发；历史记录保持。
- 分享帖子被删除/下架后卡片不泄露旧内容，图片格式/大小限制及参数错误响应正确。
- 通知三分类计数，按页ID已读、评论成功目标后单条已读、显式全部已读，后续新通知保持未读。
- 跨页评论/回复定位、旧null目标、删除/下架/跨帖目标回退，不泄露不可见内容。
- 旧数据库升级后原账号/帖子/衣橱等回归。

前端或测试反馈问题后，由后端开发者定位修复，不把开发自测和独立验收混为一项。
