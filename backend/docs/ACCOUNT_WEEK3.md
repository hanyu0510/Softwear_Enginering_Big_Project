> 这是第三周历史交接。最后一周新增邮箱验证、封禁登录、隐私与批量通知已读，请同时阅读 [ACCOUNT_FINAL_WEEK.md](ACCOUNT_FINAL_WEEK.md)。第三周“无需迁移”仅指当时简介/搜索/统计，不代表本轮没有新增表列。

# 账号第三周接口交接

本轮在已有账号字段错误提示补丁上增补；只改账号后端、对应测试与本文档。前端页面需要另行接入。接口前缀 `/api/v1`，私有接口均使用 `Authorization: Bearer <token>`；外层 `{code,message,data,requestId}` 和现有错误码不变。

## 个人简介

`PATCH /me` 新增可选 `bio`。示例 `{"bio":"喜欢简约穿搭"}`。

- 字符串，去首尾空白后最多200字符；空字符串清空，省略不变，null不合法。
- 超长或类型不合法：HTTP400/code40001/data=null。一次资料修改任一字段不合规不保存其他字段。
- `GET /me`、登录成功 user、PATCH成功资料增加 bio，旧数据库null读为 `""`。
- 沿用 users.bio，无需迁移或重置数据库。公开作者资料、帖子作者信息读取同一字段，不公开邮箱或凭据。
- 刷新接口保持原来的 token/expiresIn，不新增 user，刷新后资料调用 GET /me。
- 简介是公开文本，请在页面上以文本渲染。

## 三个个人列表搜索

`GET /me/posts`、`GET /me/likes`、`GET /me/favorites` 新增可选 `keyword`。

示例：`GET /me/favorites?keyword=冬季&page=1&pageSize=20`。

- 去首尾空白后最多100字符；省略、空字符串、全空白均不筛选。
- 标题或正文的字面子串匹配，支持中文；百分号、下划线、反斜线按普通字符处理。不是全站搜索。
- 仍只读本人发布/点赞/收藏关系中的正常帖子。先筛选后计数和分页；排序及社区卡片结构不变。
- data仍为 `{list,total,page,pageSize}`；无匹配total=0。超出最后页list为空但total保留实际值。
- keyword超长：HTTP400/code40001，message为“搜索关键词最多100个字符”。
- 前端使用查询参数编码，开始新搜索或清空搜索时重置page=1，补充加载/无匹配/错误状态。

## 获赞与收藏统计

新增 `GET /me/interaction-stats`，data示例：

```json
{"received_like_count":2,"received_favorite_count":3,"received_total_count":5}
```

只统计本人正常帖子收到的他人真实注册账号点赞关系及帖子收藏关系。分别计数后相加；一个人给一个帖子点赞和收藏算两次不同互动。重复操作不重复加，取消后减少；删除或下架帖子不计，恢复正常重新纳入。

排除自己的互动、游客纯计数点赞、无登录凭据的种子作者、缺失用户关系、衣物收藏。与“我点过的赞/我收藏的帖子数”不同，不累加posts.like_count。请社区负责人确认此口径，前端对应标注“获赞与收藏”。

请求不接收可切换统计对象的userId。无有效身份返回401；适配器缺失返回503/code50001，不伪装为零。主页进入或相关互动结束后重新请求统计。

## 内部适配器与分工

默认注入的账号侧 SQLiteCommunityGateway 已读取真实公共数据库，无需社区新增接口或双写。

```python
list_posts(conn, *, user_id, kind, page, page_size, keyword="")
interaction_stats(conn, *, user_id)
```

如果改用自定义CommunityGateway，需要同步支持这两个契约。

前端负责人接入简介编辑、三列表搜索、统计展示，以及点击头像触发已有头像上传流程。点击头像本身是前端交互，本补丁不包含前端改动；已有头像上传/关联接口继续使用。

本轮不包含IP、私信、性别/生日等字段；社区authorId长度34位问题属于独立修复。

## 验证范围

测试使用隔离临时数据库与真实注册账号，包括：简介公开读取/账号隔离/清空/边界/原子性/重启保存；三列表标题正文搜索/中文/通配符字面处理/分页计数/隐藏删除过滤；真实社区HTTP点赞收藏幂等与取消、匿名点赞排除、自己及其他账号隔离。

运行测试前安装项目依赖及pytest。仓库根目录进入backend后运行：

```bat
.venv\Scripts\python.exe -m pytest tests/test_account_validation.py tests/test_account.py tests/test_account_integration.py tests/test_account_avatar.py tests/test_account_post_lists.py tests/test_feed.py tests/test_public_post_images.py -q -o addopts="" --tb=short
```

本地页面联调仍需重启后端使新代码生效，并让前端接入新增接口；自动测试通过不表示页面已实现。
