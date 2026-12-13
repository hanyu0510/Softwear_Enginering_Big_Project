# 通知精确定位评论与分类已读（2026-12-13）

基线：GitHub main ce0daf3，加上已应用的 account_final_week_update、account_smtp_format_update。当前交付包含账号后端、社区评论查询及后端测试；参考前端已撤回，页面由前端同学接入；不修改.env、SMTP凭据或数据库结构。

## 前端待接入的目标行为

- 评论通知：打开收到的那条新评论，加载所在页，滚动、聚焦并高亮。
- 回复通知：定位触发通知的新回复，而不是被回复的父评论；父评论引用仍沿用社区规则。
- 目标评论删除、下架、不存在或不属于该帖：只显示正常可见评论，回退第一页和评论区，提示“该评论已删除、下架或不可查看，已返回评论区。”
- 整个帖子不可见：保留“帖子已不可用”状态，不绕过可见性读取评论。
- 旧通知没有可定位ID：保留打开评论区，不猜评论、不当成新定位失败。
- 网络/服务故障：展示真实错误与重试入口，不伪装成评论已删除。

## 账号通知响应

`GET /api/v1/notifications` 每条通知新增 `comment_id: string | null`，原 target_type/target_id 不变，继续指向帖子，既有前端可忽略新字段。

评论/回复复用社区已持久化的事件编号 comment:<新评论ID>、reply:<新回复ID>；不另存第二份关系，也不增加列。仅接受对应类型/帖子目标/正确前缀；有评论记录时核对帖子和作者。无法关联的旧通知返回null。软删除和硬删除的已知事件可保留ID以便明确回退，但不返回不可见正文。内部event_key仍不对外返回。

点赞/收藏/关注的comment_id为null。此字段不提供读取不可见内容的权限。

## 社区评论定位查询

现有 `GET /api/v1/posts/{post_id}/comments` 新增可选 `commentId`（1～128字符），pageSize仍为1～100。使用定位参数时，page由后端按当前可见评论计算，调用者传入的合法page会被定位结果覆盖。

示例：

`GET /api/v1/posts/p_example/comments?commentId=c_example&pageSize=100`

成功保留 `{list,total,page,pageSize,hasMore}`，定位请求额外返回：

```json
{"targetCommentId":"c_example","targetFound":true}
```

定位排序与列表相同：created_at ASC、id ASC。计数、目标所在页、返回列表使用同一SQLite快照；先过滤非normal评论和无有效作者的记录，再计算位置。同时间评论以ID稳定排序，不能按全部评论算页码后再过滤。

目标不可查看时返回HTTP200、第一页和targetFound=false；不区分跨帖、隐藏、删除或不存在，不能泄露目标内容。帖子本身不可见仍为40401。不传commentId时保持原有响应键及分页行为；非法参数沿用社区HTTP422/code40001。通过SAVEPOINT兼容已有调用方事务，不提交调用方的修改。

## 前端接入要求（尚未接入）

通知链接带commentId和discussion=1，保留通知列表来源与页码。帖子页请求目标所在页后，用服务端返回的page更新分页状态；DOM渲染后按目标元素滚动并聚焦，显示“通知对应的评论”并持续高亮。手动翻页清除高亮；同一帖子切换commentId重新定位。异步请求取消、组件销毁和加载序号避免旧请求回写或晚到聚焦。ID经过限定后才进入路由，定位不依赖拼接CSS选择器。

## 当前已读规则

进入消息首页不自动清除通知；赞和收藏、关注在分类当前页成功展示后按ID批量已读，评论和回复在目标成功加载后单条已读。提供显式“互动通知全部已读”按钮。删除或不可见目标保留未读，可由用户主动全部已读。本规则取代早期自动清除全部历史通知的方案。私信及完整契约见 MESSAGES_AND_NOTIFICATIONS.md。

## 本机验证

后端：在backend目录执行原全量pytest命令（排除test_debug_ui_e2e.py）。新增test_notification_comment_target.py覆盖真实评论/回复通知、跨页与同时间边界、过滤后页码、跨帖/隐藏/删除回退、旧通知、权限与外层事务。

当前前端没有本次专项脚本或新增页面，不要执行旧说明中的 npm run test:notifications。前端负责人按上述接口接入后，再由测试负责人独立验证定位、回退和已读时机。

用户Windows最终后端回归：311 passed，1 warning，275.42秒；前端撤回和原数据保留已确认。历史参考前端的页面测试不表示正式前端完成。完整分工及交接见 ACCOUNT_BACKEND_HANDOFF.md。
