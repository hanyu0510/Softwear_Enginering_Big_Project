# 我的衣橱后端联调说明

本文记录衣橱后端已经实现的接口、运行方法和跨模块接缝。字段与错误码以组内《开发对齐文档》为准。

## 启动与调试页

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:APP_ENV = "development"
$env:WARDROBE_AI_PROVIDER = "mock"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

- 衣橱调试页：`http://127.0.0.1:8000/debug/wardrobe`
- Swagger：`http://127.0.0.1:8000/docs`
- 健康检查：`http://127.0.0.1:8000/health`

公共服务已经接入账号模块的真实会话。开发环境仍保留 `Authorization: Bearer dev:<用户ID>` 便于隔离测试，例如用户 A 使用 `dev:user_a`，用户 B 使用 `dev:user_b`；此格式在生产环境不可用。

`WARDROBE_AI_PROVIDER=mock` 只模拟识别和多件拆分流程，不声称真正看懂了图片。真实服务使用 `openai_compatible`，从服务端环境读取地址、模型和 Key。普通账号加载页面、体检和本地以图搜衣不会调用模型。未配置或设为 `disabled` 时，识别接口返回 `50002`，其余衣橱功能仍可使用。

## 已实现接口

所有 JSON 成功响应为：

```json
{"code": 0, "message": "ok", "data": {}, "requestId": "req_xxx"}
```

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/v1/uploads/image` | 上传 JPEG、PNG 或 WEBP，校验真实图片并生成缩略图 |
| GET | `/api/v1/uploads/{fileId}` | 受控读取原图；`?variant=thumb` 读取缩略图，权限规则见下文 |
| GET | `/api/v1/items` | 当前用户列表，支持类别、季节、颜色、关键词和分页 |
| POST | `/api/v1/items` | 使用已上传的 `imageFileId` 手动新增并直接确认 |
| GET | `/api/v1/items/{id}` | 本人可看全部状态；他人只能看已确认的公开单品 |
| PATCH | `/api/v1/items/{id}` | 只更新实际传入字段，支持 `is_favorite` |
| DELETE | `/api/v1/items/{id}` | 软删除，保留图片和历史引用基础 |
| POST | `/api/v1/items/{id}/confirm` | 把 AI 待确认记录改为 `confirmed` |
| POST | `/api/v1/ai/recognize` | 使用 `imageFileId` 建立识别记录 |
| POST | `/api/v1/ai/retry/{itemId}` | 重试本人处于 `failed` 的识别记录 |
| GET | `/api/v1/ai/quota` | 查询当天真实识图已用、上限和剩余次数 |
| POST | `/api/v1/ai/recognize/batch` | 一张图拆分 1～8 件候选；一次模型调用 |
| GET | `/api/v1/ai/recognize/batch/{batchId}` | 查询候选、裁剪图和处理状态 |
| POST | `/api/v1/ai/recognize/batch/{batchId}/confirm` | 核对字段后导入选中的候选 |
| PATCH | `/api/v1/items/batch` | 原子修改多件本人衣物 |
| POST | `/api/v1/items/{id}/replace-image` | 更换为本人未被占用的上传 |
| GET / POST | `/api/v1/wish-items` | 查询心愿衣橱、收藏他人公开单品 |
| DELETE | `/api/v1/wish-items/{id}` | 删除本人的心愿记录 |
| POST | `/api/v1/wish-items/{id}/copy-to-wardrobe` | 在来源仍公开时复制图片和字段到本人衣橱 |
| GET / POST | `/api/v1/saved-outfits` | 查询或保存本人套装，支持 `scene` 场景筛选 |
| GET / PATCH / DELETE | `/api/v1/saved-outfits/{id}` | 套装详情、修改和软删除 |
| POST | `/api/v1/wardrobe/search/natural` | 中文自然语言检索，返回解析条件、匹配原因和衣物 |
| GET | `/api/v1/wardrobe/insights` | 返回可视化所需的类别、颜色、季节和搭配参与统计 |
| POST | `/api/v1/wardrobe/search/image` | 本地图片指纹和标签检索，不消耗 AI 额度 |
| GET | `/api/v1/wardrobe/audit` | 重复、缺字段、异常状态、坏图和未使用上传 |
| POST | `/api/v1/wardrobe/duplicates/merge` | 合并用户确认的重复项并维护引用 |
| POST | `/api/v1/wardrobe/duplicates/ignore` | 忽略一对误报 |
| POST | `/api/v1/wardrobe/orphans/cleanup` | 删除勾选且无引用的上传 |

## 两条新增流程

### 手动新增

1. `POST /api/v1/uploads/image`，保存响应中的 `fileId`。
2. `POST /api/v1/items`，把该值作为 `imageFileId` 提交。
3. 新记录为 `source=manual`、`verify_status=confirmed`。

### AI 建议后确认

1. 上传图片取得 `fileId`。
2. `POST /api/v1/ai/recognize`：`{"imageFileId":"file_xxx"}`。
3. 成功后记录为 `pending`；先用 `PATCH /items/{id}` 修正字段。
4. `POST /api/v1/items/{id}/confirm` 后才变成 `confirmed`。
5. AI 不可用时返回 `50002`；同一个 `imageFileId` 可以立即改走手动新增，旧失败记录会软删除，其他接口不受影响。

## 当前跨模块接缝

- 账号模块：替换开发认证依赖，返回可信 `user_id`；不得从请求体读取用户 ID。
- 数据库模块：当前统一采用 SQLite 和 SQLAlchemy 2。除原有上传、衣物、心愿和套装表外，新增 `wardrobe_media_fingerprints`、`wardrobe_duplicate_ignores`、`wardrobe_ai_cache`、`wardrobe_ai_usage`、`wardrobe_recognition_batches`、`wardrobe_recognition_candidates`。运行时 `create_all` 可创建新表；正式环境迁移脚本仍由数据库负责人接管。
- 推荐模块：调用 `app.modules.wardrobe.service.list_recommendation_candidates`，支持 `owned` 和 `owned_and_wish`，只返回已确认自有衣物及合法可用的心愿单品。
- 社区模块：收藏公开单品应复用 `/wish-items` 的业务，不要与 `/favorites` 双写两份记录。
- 前端模块：正式页面可参考调试页的请求方式，但调试页不替代正式 Vue 衣橱页面。

### 图片读取权限

`GET /uploads/{fileId}` 对原图和缩略图使用同一套规则：上传者本人可读；已确认的公开单品图片可读；由上传者本人发布且状态仍为 `normal` 的帖子附件可读。帖子删除或下架后，如果没有其他正常帖子继续引用，其他用户读取统一返回 `40401`。帖子中的地址不能单独作为公开依据，帖子作者必须与图片上传者一致，未发布的私人衣橱图片仍不可被其他用户读取。

## 衣橱第二阶段流程

### 保存套装

1. 从 `GET /items` 取得本人已确认衣物。
2. `POST /saved-outfits` 提交 `name`、2～8 个 `itemIds`、`sceneTags`，可选 `sourceType/sourceId`。
3. 后端重新校验全部衣物的用户、删除和确认状态，保存明细顺序与快照。
4. 衣物后续软删除时，套装详情保留名称等快照，但图片地址不再返回。

### 自然语言检索

`POST /wardrobe/search/natural` 请求示例：

```json
{"query":"找秋季通勤的浅色上衣","page":1,"pageSize":20}
```

系统先用词典提取类别、季节、场合、风格、颜色、保暖度和收藏状态。条件已明确或只剩普通名称时直接查库。遇到穿着历史、用途描述或“出门背什么”等词典没有解释的说法时，才尝试用 Qwen3.5-4B 补充条件。这个判断依赖词典和常见口语表达，不能覆盖所有问法。

模型只接收本次搜索词，不接收衣橱数据。后端限制可用标签，检查关键词是否来自原句，再用 SQLAlchemy 参数查询当前用户已确认且未删除的衣物。返回的 `intent.parser` 为 `rules` 或 `qwen`，`intent.notice` 是可选提示，`list[].matchReasons` 说明匹配原因。衣橱没有穿着历史，搜索“我之前穿过白色上衣”时会提示这一点，并按白色和上衣查找。

- 本机复用 `openai_compatible` 的 `http://127.0.0.1:11434/v1` 和 `qwen3.5:4b`，仅文字搜索需要强制使用 CPU 时设置 `WARDROBE_SEARCH_CPU=true`。其他外部模型地址不自动接收搜索词。
- 已配对的环境需同步更新后端与运行模型的电脑，沿用原配对文件并重启双方服务。模型端按原命令启动，需要 CPU 时追加 `--search-cpu`。配对端点 `POST /v1/wardrobe/search-intent` 仅接受 `query`，每分钟最多 12 次。模型端仍用旧版本时，搜索自动退回本地规则。
- 每个后端进程最多缓存 256 条解析结果，按用户和原句区分，有效期 30 分钟。重复查询仍会重新查库。常规复杂查询最多等待模型 7 秒。去掉穿着历史后已有完整条件时只等 0.15 秒。模型忙、超时或返回无效格式时先按规则查找，稍后完成的有效解析可供再次搜索使用。

### 实用衣橱体检

`GET /wardrobe/audit` 返回可以直接处理的五类问题：疑似重复、关键资料缺失、识别失败或超时、原图/缩略图缺失、无引用上传。重复候选使用文件摘要、感知哈希和低分辨率颜色签名，只提示、不自动合并。清理前再次检查衣物、识别批次、套装/心愿快照和正常帖子引用。

`GET /wardrobe/audit?page=1&pageSize=50` 返回各检查项同一页的明细。页码从 1 开始，默认每类 50 条，每页最多 100 条。各类的完整数量以 `summary` 为准。切换检查项时回到第一页，当前列表显示不全时用当前分类的总数判断是否加载下一页。首次检查会计算已确认衣物的图片指纹，后续检查复用已有指纹。损坏、缺失的图片不会中断整次检查。

`GET /wardrobe/insights` 保留类别、颜色和季节分布，`untaggedSeasonCount` 表示未标季节的件数。未参与已保存穿搭的单品按 `unusedPage` 和 `unusedPageSize` 分页，默认第 1 页、每页 5 件，最多 100 件。页面显示总数用 `summary.unusedItems`，展示预览用 `unusedItemList`。没有保存穿搭时仍返回空列表，不推断实际穿着频次。

### 课堂演示

测试和答辩账号登录后，网页预取体检首页，依次准备单件和批量示例，最后准备衣橱映记。第一次请提前登录演示浏览器。换电脑后，同一后端可复用该账号已有的识图缓存和未变化的短片，仍需下载视频。

- `GET /api/v1/wardrobe/examples/{kind}` 提供项目自带的两张图片，kind 为 `single` 或 `batch`。上传页可直接选图，也可以自行上传新照片。
- `POST /api/v1/wardrobe/examples/{kind}/prepare` 只允许两个演示账号使用已配对或本机的 Qwen3.5-4B。每张图首次识别计入额度，重复命中不扣额度，不创建衣物和上传记录。新照片仍要实际识别。
- `POST /api/v1/wardrobe/recap?versioned=true` 额外返回版本、已确认件数和生成时间（毫秒时间戳）。下载时可传 `?version=版本`，衣橱已变化时返回 409。演示账号可以在当前网页会话中播放已下载的短片，面板标明拍摄时的件数和时间，退出账号后清除。增删衣物不等待渲染。要展示改动后的内容，点“重新生成”，新版本需要重新渲染。

### 衣橱映记

登录后调用 `POST /api/v1/wardrobe/recap`，无需请求体。后端根据本人的已确认衣物生成竖屏 MP4，至少要有一张可用的衣物照片。总件数、类别、颜色和季节按全部已确认衣物统计。画廊从整个衣橱选出最多 9 件，优先覆盖不同类别、款式和颜色。另有四季和常用单品特写。有至少 4 件带图衣物且完全没有季节标签时，四季页改为单品展示，不推测季节。

本地和配对服务生成 36 秒年度版。带图衣物至少 15 件时生成 48 秒版，增加分类数量动画和翻页照片墙。照片墙最多展示 36 张去除元数据的缩略图，最长边 224 像素。独立配置的非配对外部服务仍使用原有的 26 秒协议。

年度取当前已确认且未删除衣物中最新的入库年份，按北京时间统计这批衣物的入库月份。穿搭按该年创建且仍保留的套数统计，特写优先选在其中出现次数最多的带图单品。入库日期不代表购买日期，出现在穿搭里也不代表穿过。色卡、类别、收藏和衣橱总数均为当前快照。

部署时先更新并重启配对渲染服务，再更新网站后端。新渲染服务兼容旧请求，新网站会多发送 `review` 年度汇总字段。旧版严格校验请求的渲染服务不接受该字段。无需迁移数据库或更换配对密钥。新版本会重建一次短片缓存，演示前用演示账号生成并播放一次。

首次请求同步生成，请预留渲染时间。成功后按 `data.url` 请求 `GET /api/v1/wardrobe/recap/video`。两次请求都要带登录凭证。网页端可用带认证头的 fetch 读取 Blob 后交给 video 播放。衣橱内容未变时重复生成会返回 `data.cached=true`。内容改变后旧视频不可读，请重新生成。渲染进程忙时返回 409，请稍后再试。

#### 网站在云服务器，识图和短片在个人电脑

网站和 API 仍由服务器提供。个人电脑主动建立 SSH 反向转发，云端后端只访问本机回环端口 18170，随后通过固定证书的 HTTPS 请求个人电脑上的衣橱服务。两台机器可以在不同网络。无需在公网开放 18169、18170 或 Ollama 的 11434 端口。

**服务器负责人**先将模型负责人私发的 `wardrobe-setup.json` 上传到自己在服务器上的主目录，例如 `~/wardrobe-setup.json`。文件含密钥，不要放在仓库或网站公开目录。登录 Ubuntu 服务器，在项目根目录运行

```bash
git pull --ff-only origin main
sudo bash deploy/setup-wardrobe.sh
```

- 适用于已运行 OpenSSH 的 Ubuntu 主机，网站后端和 SSH 服务须共享网络。Docker 默认桥接网络下的后端无法直接访问宿主机的回环端口，请先确认部署方式。
- 脚本默认将 `backend/data/wardrobe-pair.json` 交给执行 sudo 的用户。如果后端由其他账号运行，在命令末尾加 `--app-user 实际用户名`。服务器只需安装常规 `requirements.txt`。
- 脚本备份现有 SSH 配置，创建专用账号 `yida-wardrobe`，只允许反向监听 `127.0.0.1:18170`，校验配置后重载 SSH。同一配对文件可以重复使用。发现已有账号或密钥冲突时停止，不覆盖旧配置。脚本不重启项目，不修改数据库和防火墙。
- 成功后，将输出中以 `yida-wardrobe` 开头的那一行和服务器地址私发给模型负责人。若有端口映射，发实际外部 SSH 端口。无需发送登录密码或私钥。重启网站后端，妥善保管传输文件。若使用 Nginx，建议为视频等长请求设置 `proxy_read_timeout 420s`。

**模型负责人**在个人电脑的 `backend` 虚拟环境安装 `requirements.txt` 和 `requirements-recap.txt`，准备中文字体、OpenSSH 客户端和 Ollama，运行 `ollama pull qwen3.5:4b`。执行 `python -m scripts.wardrobe_host --prepare-cloud`，只私发 `data/wardrobe-host/wardrobe-setup.json`。保留本地目录，勿发送 `host.key` 或 `tunnel.key`。

收到服务器回复后，把从 `ssh-ed25519` 开始的完整公钥保存为 `backend/data/wardrobe-host/cloud-server.pub`，在 `backend` 虚拟环境执行 `python -m scripts.wardrobe_host --cloud yida-wardrobe@服务器地址 --port 22`，按实际信息替换。运行期间断线会自动重试。重启电脑后需要重新启动该命令。个人电脑关机或休眠期间无法生成新结果。

**检查连接** 等个人电脑启动后，在服务器的 `backend` 虚拟环境运行 `python -m scripts.wardrobe_host --check` 验证两个接口，不消耗识图额度。然后用正式网页上传演示图片并生成一次短片。

配对文件包含两把独立密钥，禁止放在前端、公开目录或 Git。配对启用后自动选择 `qwen3.5:4b` 和两个服务地址，仍遵守识图每日额度。移走配对文件并重启可恢复原来的环境变量配置。前端调用方式不变，网站访客无需配对。演示前在**实际网站**用同一账号、同一张原图和同一识图模式预热，短片生成后保持相关衣橱数据不变。个人电脑测试库的缓存不会自动同步到云端。

#### 两台电脑在可互访的局域网

个人电脑改用 `python -m scripts.wardrobe_host --lan`，只向可信网络开放 TCP 和 UDP 18169。将 `data/wardrobe-host/wardrobe-pair.json` 私发给运行后端的同学，放到后端的 `backend/data/wardrobe-pair.json`，重启后按上面的检查步骤验证。此文件与 `cloud/` 下的版本用途不同。局域网优先广播发现服务，失败时使用配对时的地址。网络隔离时可换到能互访的热点，重启服务后重新复制最新的局域网配对文件。

#### 联调时使用远程短片服务

前端接口不变。启动公共后端之前，在同一个 PowerShell 窗口设置以下变量。用服务提供者私发的值替换占位符，原有数据库和识图配置保留。重启后端生效，组员的电脑只需安装常规 `requirements.txt`。

```powershell
$env:WARDROBE_RECAP_BASE_URL = 'https://<服务地址>/v1'
$env:WARDROBE_RECAP_API_KEY = '<独立的短片密钥>'
$env:WARDROBE_RECAP_TIMEOUT_SECONDS = '360'
```

只连接受信任的服务。后端按需发送最多 14 张去掉元数据的缩小图，以及出镜衣物信息和衣橱统计。登录凭证、账号 ID、数据库和文件路径留在公共后端。通过临时隧道联调时，建议只用演示图片。地址过期后更新配置，密钥不要发到群里、提交到 Git 或写入前端。首次生成可能需要约两分钟，请为代理和客户端留足时间。生成成功后由原后端校验、缓存并按账号提供视频，播放已缓存的视频无需连接渲染机。

#### 运行渲染服务或本地生成

仅生成视频的电脑需要在 `backend` 目录安装 `python -m pip install -r requirements-recap.txt` 和中文字体（如微软雅黑或 Noto Sans CJK SC）。可选用 [U²-Net 小模型](https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2netp.onnx) 做本地抠图，保存为 `data/tools/recap-u2netp.onnx`。没有模型时展示照片卡片。生成过程不调用付费 API。

独立启动时将 `WARDROBE_RECAP_API_KEY` 设置为独立的随机密钥（可用 `python -c "import secrets; print(secrets.token_urlsafe(36))"` 生成），运行 `python -m uvicorn app.modules.wardrobe.recap_worker:create_worker --factory --host 127.0.0.1 --port 18168`。服务只处理带有效密钥的 `POST /v1/wardrobe/render`，不加载业务数据库。跨机访问使用 HTTPS，回环测试允许 HTTP。每个进程一次生成一部，临时文件在响应前清理。

公共后端的短片地址和密钥均留空时仍使用本地生成。只设置其中一个会返回 503。识图地址和密钥不会自动用于短片服务。

### 批量识图与额度

上传一张含多件衣物的照片后调用 `POST /ai/recognize/batch`，后端用一次模型请求取得候选位置并生成私有裁剪图。前端逐件修改名称、类别等字段，再调用 `confirm` 导入勾选项。

真实调用按用户每天限次，调用前先查同图同模型缓存；429 不自动重试。配置项为 `WARDROBE_AI_BASE_URL`、`WARDROBE_AI_API_KEY`、`WARDROBE_AI_MODEL`、`WARDROBE_AI_TIMEOUT_SECONDS` 和 `WARDROBE_AI_DAILY_LIMIT`。Key 不进入响应、日志或 Git。

## 测试

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest
```

自动化测试覆盖：原有衣橱回归、实际问题体检、重复忽略与合并、批量修改、更换图片、引用安全清理、单图多衣拆分确认、本地以图搜衣、真实供应商请求格式、429 不重试、每日额度，以及浏览器端完整点击流程。自动测试不调用真实付费 API。
