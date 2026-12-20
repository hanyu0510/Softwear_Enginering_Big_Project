# 账号后端最后一周交接（2026-12-13）

基线：GitHub main `ce0daf319a832c7aeb6f2f8187c34b32416fb091`。本补丁已包含之前单独提供的封禁登录修复，不要重复应用旧的 account_banned_login 补丁。

## 1. 本次功能与边界

- 校验 `users.status`：密码正确但 banned 的账号登录返回 HTTP403 / code40301；已撤销会话返回40101，尚未撤销但用户已 banned 的会话返回40301。刷新和私有接口再次校验状态。找回密码不会解除封禁；解封后可用当前密码重新登录。
- 注册、找回密码、修改邮箱接入真实 SMTP 邮件验证码。已有账号可正常登录，无需重新注册。登录后改密码仍验证原密码，不强制额外邮件验证码。
- 默认不公开关注名单、粉丝名单、收藏列表；本人名单一直可用，公开主页的关注/粉丝数量保持原有展示规则。
- 批量与全部已读接口；GET列表只读。消息首页不清未读，赞/收藏/关注仅当前页展示后批量已读，评论/回复目标成功加载后单条已读，全部已读为显式按钮。
- 统一保持 `{code,message,data,requestId}`，既有错误码不变，新增校验提示不回显验证码、密码或SMTP异常。

本轮后续增量包含通知分类已读、具体评论定位及一对一私信的后端接口，见 MESSAGES_AND_NOTIFICATIONS.md；参考前端已撤回，待前端负责人接入。验证码表单、邮箱修改和隐私设置仍按既有契约联调。

## 2. 本地 SMTP 配置

保留你自己的 `backend/.env`，在末尾追加 `.env.example` 中的 ACCOUNT_SMTP_* 与 ACCOUNT_EMAIL_CODE_SECRET，不能用示例文件覆盖已有Key。

| 变量 | 含义 |
| - | - |
| ACCOUNT_SMTP_HOST | 邮箱服务商提供的SMTP域名 |
| ACCOUNT_SMTP_PORT | 默认465；服务商要求STARTTLS时通常587，按服务商实际填写 |
| ACCOUNT_SMTP_SECURITY | `ssl` 或 `starttls`，强制校验证书，不支持明文模式 |
| ACCOUNT_SMTP_USERNAME | SMTP登录账号 |
| ACCOUNT_SMTP_PASSWORD | 本机邮箱授权码，不能发到聊天/提交Git |
| ACCOUNT_SMTP_FROM | 获准发送的完整邮箱地址，与服务商要求一致 |
| ACCOUNT_SMTP_TIMEOUT | 连接/操作超时秒数，默认10，范围1～30 |
| ACCOUNT_EMAIL_CODE_SECRET | 至少32字符的独立随机密钥，用于验证码摘要与限流标识；所有后端进程共用且不要频繁更换 |

在本机用 `.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"` 生成密钥，填入本机.env，不把输出发给他人。启动时读取 backend/.env，系统环境变量优先。修改配置后重启后端。未配置SMTP或密钥时发送接口返回503，不伪造已发送；验证码流程仍然要求验证码，旧账号登录不受影响。

服务商是否启用SMTP、授权码、发送额度及实际投递需在本机验证。测试中替换SMTP传输，不代表真实邮件已经成功送达。

## 3. 验证码与认证接口

路径均省略 `/api/v1`。验证码为严格6位数字字符串，前端使用文本输入避免丢失前导0。

| 方法 / 路径 | 请求 | 结果 |
| - | - | - |
| GET `/auth/config` | 匿名，无请求体 | `{emailVerificationRequired:true}`，仅公开功能开关 |
| POST `/auth/email-code` | `{email,purpose,oldPassword?}` | `{expiresIn:600,resendAfter:60}`，不含验证码 |
| POST `/auth/register` | `{email,password,nickname,verificationCode}` | 成功data=null，不自动登录 |
| POST `/auth/forgot-password` | `{email,newPassword,verificationCode}` | 验证后改密，撤销目标账号所有会话，不改变status |
| PATCH `/me` | 修改邮箱时 `{email,oldPassword,verificationCode}`，需Bearer | 更新后完整本人资料，保持当前有效会话；其他资料可单独修改 |
| POST `/me/change-password` | `{oldPassword,newPassword}`，需Bearer | 原流程保留，成功撤销全部会话并重新登录 |

`purpose` 仅允许 `register`、`reset-password`、`change-email`。换邮箱的验证码发送到**新邮箱**，发送和提交修改均验证原密码；绑定本人ID与当前密码版本，其他用户不能使用。注册与找回验证码不能混用。邮箱归一规则不变。

`GET /me` 和登录user新增 `email_verified:boolean`。旧账号初始false不阻止登录，新注册/邮箱验证成功后true。验证码错误40001、邮箱冲突40901、限流42901、邮件未配置/发送失败50001（HTTP503）。未知找回邮箱的发送请求同样返回通用成功文案且不发邮件；提交重置统一提示验证码无效，不沿用“邮箱不存在404”。

验证码10分钟有效、单次消费；每次获取新码会废弃同邮箱同用途旧码，发送失败也不会恢复旧码。间隔60秒，同邮箱所有用途合计每小时5次，同请求IP每小时20次（网络入口使用实际连接IP，不信任前端自填转发头）。同一有效码最多5次错误，错误次数落库，应用重启不重置。请求计数包含发送失败及未知找回邮箱。发送过程不持有数据库写锁；并发新请求不会使旧发送任务重新激活。过期数据在发送时按24小时清理。

验证码摘要、消费状态与业务更新使用同一事务；错误次数提交，其他资料不部分保存。密码修改后旧找回/换邮箱验证码失效。服务端无公开测试码、返回码或日志打印码。

## 4. 隐私接口

| 方法 / 路径 | 说明 |
| - | - |
| GET `/me/privacy-settings` | 登录后读取本人四个开关，无记录时全false |
| PUT `/me/privacy-settings` | 四个严格布尔值，不能传字符串或0/1；兼容旧客户端仅提交原三个字段，省略 likes_public 时保留已存值 |
| GET `/users/{id}/following` | 对方关注名单，分页 |
| GET `/users/{id}/followers` | 对方粉丝名单，分页 |
| GET `/users/{id}/favorites` | 对方收藏的正常可见帖子，分页，支持keyword |
| GET `/users/{id}/likes` | 对方点赞的正常可见帖子，分页，支持keyword |

```json
{"following_public":false,"followers_public":false,"favorites_public":false,"likes_public":false}
```

用户可独立开启各项。默认仅本人可看，关闭时访客/其他用户请求40301，目标不存在40401；提供失效Bearer则40101。名单权限检查与查询使用同一数据库快照。本人 `/me/following`、`/me/followers`、`/me/favorites`、`/me/likes` 不受开关影响。公开数量保持现有规则，不能因为数量公开而绕过名单权限。

公开收藏和点赞必须过滤非正常（含隐藏、删除、草稿或不存在）帖子；卡片 `is_liked/is_favorited/is_following` 按当前**查看者**计算，不能泄露列表主人的额外互动状态。公开关注/粉丝条目不含邮箱或凭据。分页返回既有 `{list,total,page,pageSize}`。

2026-12-20 点赞隐私增量：初次启动自动为旧库增加 likes_public（默认0），保留原三个开关及原点赞记录，重复启动不重置。先部署后端再更新前端，确保新前端可读取四项；回退旧后端需协调恢复备份或兼容修复（旧版使用四列位置式 INSERT）。

## 5. 通知接口与前端处理

- `PUT /notifications/read`：`{"ids":["ntf_x","ntf_y"]}`；1～100条，后端去重，只允许本人通知；混入其他用户或不存在ID，整批40401且不修改任何通知。重复已读不报错。
- `PUT /notifications/read-all`：用户点击“互动通知全部已读”时调用，不影响私信。
- 两接口成功data：`{"updatedCount":2,"unreadCount":0}`。未读数是当前事务提交时的本人全量未读数；后续新通知需重新拉取。
- 单条和批量接口保持兼容；消息首页GET不写入，当前页及目标加载规则见 MESSAGES_AND_NOTIFICATIONS.md。

前端需要补：验证码发送与倒计时/重发、注册找回换邮箱输入、隐私设置四个开关、公开名单403提示。通知分类、已读、精确评论定位与私信后端已实现；自动调用时机、页面及未读角标待前端负责人接入。遇401走现有单次共享刷新；40301封禁提示需清理本地身份并回登录，不能无限刷新；改密/重置/退出清理token和旧用户状态。跨账号切换丢弃旧请求结果。

## 6. 数据库与回归

启动时兼容现有SQLite，不删库：users新增email_verified（旧数据默认0），新增account_email_codes、account_email_requests、account_privacy_settings三张表和索引。原status、历史通知和已读状态保留。参考建表SQL同步两份；不要在现有库上手动重建users。修改前停后端并备份实际DATABASE_URL对应数据库。

生产和默认Settings均强制验证码。仅既有隔离回归夹具显式注入 `require_email_verification=False`，用于测试其他模块原有流程；没有部署环境变量可关闭验证码。新增验证码测试使用默认开启策略和测试专用内存收件箱，不修改生产发送器。

Windows：

```bat
cd /d "D:\大三上课程\软件工程\Yida_GitLab\backend"
.venv\Scripts\python.exe -m pytest tests --ignore=tests/test_debug_ui_e2e.py -q -o addopts="" --tb=short
```

覆盖：管理员封禁/解封真实接口、旧账号、access/refresh失效、验证码用途/用户/密码绑定、过期/单次消费/错误锁定/限流持久化、SMTP TLS配置与失败、隐私越权与关闭、真实收藏查询身份、批量已读原子性与账号隔离。实际收件及正式前端端到端由本机配置后联调。

兼容边界：旧调试注册/找回表单与早期demo自动注册脚本没有验证码输入，不能再直接走匿名注册；课堂演示由单独修复的本地专用初始化脚本创建保留.test账号，不关闭公开验证码。不要为演示在服务器上恢复无验证码重置密码。

### 制作环境实际结果

2026-12-13，Linux / Python 3.12 / pytest 9.2，执行上面的全量后端命令，结果 **273 passed, 1 warning in 94.21s**。唯一警告为Starlette/AnyIO弃用提示；浏览器E2E按约定排除。新功能含默认强制验证码的专项测试；原模块回归夹具显式关闭邮件验证以隔离验证各自业务。补丁另在干净ce0daf3基线上应用成功，修改文件逐一SHA-256一致。这是制作环境结果，不表示用户Windows或真实SMTP收件已通过。

封禁会话的前端清理：在封禁40301时可调用幂等POST /auth/logout清理HttpOnly refresh Cookie，再清理sessionStorage及旧用户数据；不要把封禁错误送入无限刷新循环。

### SMTP 邮件格式增补（2026-12-13）

真实139邮箱联调已确认SMTP登录成功、同账号网页发送可达，但程序提交返回550 Mail rejected score。发送器补齐RFC 5322 Date与每封唯一Message-ID（域取真实发件域），正文显式UTF-8 quoted-printable以保持7位兼容；中文主题和验证码内容不变。该格式修复不等同于已确定139评分拒收根因，需应用后真实投递复核；持续550时交由服务商核查SMTP策略，不能通过反复更换身份或规避反垃圾规则处理。接口字段、验证码逻辑、限流和数据库结构不变；不需要重建.env或重新生成授权码。

### 已完成的本机人工验证与通知增量

用户Windows前一版全量回归273项通过（245.12s），SMTP格式修复专项28项通过（26.49s）。配置139邮箱后，真实邮件已送达学校邮箱，验证码注册成功；忘记密码邮件验证码重置成功，随后重置前密码返回40101、新密码登录成功。以上均为本次会话实际观察/用户确认，不包含邮箱授权码、密码或token。

通知和私信增量见 MESSAGES_AND_NOTIFICATIONS.md，包含精确评论定位、分类已读和一对一文字/图片/帖子分享。启动自动增加私信表，无需改现有.env。

## 最新交接状态（2026-12-13）

用户Windows全量后端回归311项通过（1个既有弃用警告，275.42秒）。参考前端改动已撤回，原页面与原数据正常。完整能力清单、前端接入和测试分工见 ACCOUNT_BACKEND_HANDOFF.md；不将历史参考前端测试算作当前正式前端验收。

## 2026-12-14 新密码规范补充

普通用户注册password与改密/重置newPassword统一为8～128字符、含ASCII大小写字母及数字、不含空白，允许符号；不修改既有密码，登录/oldPassword保持原值与旧范围。HTTP400/code40001的message列出该字段所有不满足项。GET /auth/config新增passwordPolicy并保留emailVerificationRequired；验证码位数错误明确提示6位数字。完整前端打勾和表单交接见 ACCOUNT_INPUT_RULES.md；当前补丁不修改frontend/。
