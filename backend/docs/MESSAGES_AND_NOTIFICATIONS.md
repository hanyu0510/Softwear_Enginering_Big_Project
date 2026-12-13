# 互动通知和一对一私信（2026-12-13）

## 交付状态与前端接入约定

本次提交交付后端接口、数据增量升级、测试与接口文档。此前试做的前端消息/聊天页面及依赖已全部撤回，保留前端同学原有代码；当前前端的新通知分类、评论精确定位、私信和未读角标均需要前端同学另行接入。这里的页面描述是交接要求，不代表当前页面已经实现。

建议消息页顶部为赞和收藏、新增关注、评论和回复，下方为私信会话列表；公开主页可通过 userId 发起会话。最终路由和导航位置由前端负责人决定，后端不依赖页面放置位置。

不包含群聊、@提及、语音、通话、文件、删除会话、撤回、在线状态、对方已读回执、AI、客服或活动消息。表情可用系统键盘 emoji。图片文件选择器是否提供拍照由浏览器决定。帖子分享从公开帖子分页列表选择，不接受任意链接或私人衣物。

## 通知已读规则

- GET 列表始终只读，打开消息首页不清除任何未读。
- `GET /api/v1/notifications?group=likes|follows|comments&page=1&pageSize=8`。不传 group 保持旧全量查询兼容。likes 包含 like/bookmark，comments 包含 comment/reply。
- 响应保留 list/total/page/pageSize/unreadCount，新增 `unreadCounts:{likes,follows,comments}`。total 为当前分类总数，unreadCount 是全部互动通知未读数；私信统计独立。
- 点赞、收藏、关注分类：当前页成功加载并渲染后，只提交当前页未读 ID 到 `PUT /notifications/read`；未翻到历史分页保留未读。
- 评论、回复：列表展示不标记；跳转帖子并成功加载对应评论后，调用单条已读。找不到目标或内容查询失败不标记，用户仍可用显式全部已读。
- “互动通知全部已读”只在点击时调用 `PUT /notifications/read-all`，包含当时已有历史通知；事务完成后新来的通知仍未读。该按钮不清除私信。
- 评论通知的 comment_id 和跨页精确定位见 NOTIFICATION_COMMENT_TARGET.md。旧无评论 ID 通知成功加载评论区后可标记；写入失败显示重试提示。

## 私信规则

双方都必须是正常账号。不能给自己发私信。任意正常用户可发起；在对方回复前，发起方仅可发送一条文字，对方第一次回复也必须为文字；双方都发过文字后会话 accepted=true，开放继续聊天、图片和帖子分享。互相关注本身不会跳过首次回复规则。

单条文字去除首尾空白后 1–2000 字符；每用户每60秒最多30条新消息（数据库限流）。每账号最多1000个会话。相同 sender+clientId 重试只返回原消息，不再次计数；若重复标识携带不同内容/会话返回409。clientId 应在点击发送时生成一次，重试保持不变；前端发送失败时保留消息和重试入口，放弃重试不表示撤回可能已到达服务端的消息。

屏蔽是私信专用：任一方屏蔽即阻止双向新增消息和图片上传；历史消息仍可查看，不影响关注和评论。解除只移除本人的屏蔽，无法解除对方的屏蔽。封禁账号不能读取或收发私信，正常用户也不能向封禁账号新增发送。

## 私信 API（均需 Bearer 认证）

路径前缀 `/api/v1/messages`。返回沿用 `{code,message,data,requestId}`。

| 方法和路径 | 请求 | 结果 |
| --- | --- | --- |
| POST /conversations | `{userId}` | 创建/复用双方会话；返回 id/peer/accepted/blocked/blockedByPeer/peerActive/canSendText/latest/unreadCount |
| GET /conversations | page=1,pageSize=20（最大100） | list/total/page/pageSize/unreadCount，按最后消息序号倒序；空会话不出现在列表中 |
| GET /conversations/{id} | 无 | 同上单会话元信息；peer 仅公开字段 |
| GET /conversations/{id}/messages | pageSize=30，beforeSeq 或 afterSeq | list/hasMore；list 始终按 seq 升序；默认最新一页，beforeSeq 向旧翻页，afterSeq 拉新；二者不可同时传 |
| POST /conversations/{id}/messages | `{clientId,kind:'text',text}` 或 `{clientId,kind:'image',imageId}` 或 `{clientId,kind:'post',postId}` | 返回单条消息，不接受伪造 sender/多种内容字段 |
| PUT /conversations/{id}/read | `{ids:[消息ID]}`，1–100个 | updatedCount/本会话unreadCount；仅标已列出的对方消息，含其他会话或不存在ID时整体失败 |
| POST /conversations/{id}/images | multipart file | `{imageId}`；先上传再发 image 消息，上传失败不创建消息 |
| GET /images/{imageId} | 无 | 已鉴权图片二进制；不可通过 URL token、公开 uploads 访问 |
| PUT /blocks/{userId} | 无 | 屏蔽对方，幂等 |
| DELETE /blocks/{userId} | 无 | 解除本人的屏蔽，幂等 |

消息包含 id/seq/sender_id/client_id/kind/text/image_id/post_id/created_at/post。post 在每次读取时重新检查帖子及作者状态，含 id/title/cover；被删除、下架或作者封禁时 post=null，前端显示内容不可用。不会向发件人公开收件人 read_at。

## 图片与数据

图片最多5MiB、2000万像素，Pillow 真实解码（不信任扩展名），缩至最长边2048、重编码 WebP 并去除原始元数据；不保留动图播放。每用户每小时最多60次上传。图片存于**当前数据库同目录下的 private-messages**，不复用公开帖子上传。只有双方成员能获取已发送图片；尚未发送的图片仅上传者可预览。不能把其他人或其他会话图片附到消息。

未发送的上传暂不自动清理，以免误删发送结果未知的图片。备份现有 SQLite 时一并备份同目录 private-messages；不要把私信图片提交到 Git。升级只新增 dm_conversations/dm_blocks/dm_images/dm_messages 和索引，保留既有账号、帖子、验证码与通知。启动自动建表，参考 SQL 已同步，无需手工执行全套 schema.sql，也不需要改 .env。

## 待前端接入：同步和已读

建议前端在聊天页可见时每3秒使用 afterSeq 拉新，离开后取消请求和定时器，隐藏标签页暂停拉取与标读；回到前台继续。会话列表和未读角标可每8秒刷新。后端提供HTTP查询，没有WebSocket推送或离线系统通知。

前端应在聊天记录成功渲染后，仅把已加载的对方消息 ID 提交已读；图片需加载成功才提交。这里“展示”指已渲染的本批消息，不检测每个气泡是否实际进入屏幕视口。初次只加载最新30条，未加载历史消息保留未读，向上加载后才标记。已读接口幂等，写入失败显示重试，不能因进入列表就全部清除。

## 验证与本机验收

用户Windows最终回归：`311 passed, 1 warning in 275.42s (0:04:35)`，排除 `tests/test_debug_ui_e2e.py`；唯一警告为既有Starlette/AnyIO弃用提示。前端撤回后已确认原页面和原数据正常。

此前制作环境后端306项通过，另有17项参考前端浏览器流程和临时数据库双账号联调通过；这些仅为历史验证记录。参考前端及其测试已撤回，不作为当前仓库正式前端已接入或独立测试人员已验收的证据。最终端到端验收需等待前端接入，由测试同学执行。后端交接总表与测试分工见 ACCOUNT_BACKEND_HANDOFF.md。

本机需要两个普通测试账号，用两个浏览器配置文件/不同浏览器隔离登录：A 从 B 主页发一句文字，重复发送应受限；B 回复后 A 可继续发送文字、图片、分享帖子；验证两边会话顺序及未读数；B 屏蔽 A 后双向发送受阻，解除后恢复；退出或封禁后不得读取私信图片。

通知验收：先造超过一页点赞及评论，进入消息首页不清未读；打开赞和收藏只读当前页；评论列表不清，点一条并成功定位才清该条；最后手动全部已读。普通项目按原 backend/run.py + frontend/npm run dev 启动，**不要改用独立 classroom 演示数据库**。
