# 衣搭 YIDA · 独立 43 件胶囊衣橱穿搭演示

这是主仓库中的独立全流程 demo：输入场景、风格、城市、日期和锁定单品 → `qwen3.8-flash` 解析意图 → 本地风格/配色/材质/场合策略选款 → 单品拼贴 → Canvas A/B/C 换装游戏 → 可选真人试穿。它只使用本目录的 **43 件胶囊衣橱**（32 件既有 + 11 件 Wardrobe Expansion Round 1 新增），不接入登录、社区、私信或正式衣橱数据库。

> **2026-12-20 合并更新：** 用户授权的一轮 pixel 生成恰好调用 `qwen-image-2.1-turbo` 11 次（每件 n=1、11/11 成功、0 重试），随后本地抠成透明 RGBA 并接入 33–43 号：灰色斜肩褶皱短袖、驼色麂皮腰带A字短裙、浅粉色修身短袖T、法式斜戴草编蝴蝶结帽、白色小马标低帮板鞋、绿白格纹抽绳短裙、橄榄绿铆钉堆堆靴、迷彩字母印花及膝短裤、黑色哥特字母十字无袖背心、黑白三条纹贝壳头板鞋、深棕色 COACH 复古手提包（仅短提手）。新增素材在 `generated_pixel/{top_textures,bottoms/A,shoes/A,accessories/A}` 与 `assets/items/`；`generated_pixel/manifest.json` 新增 `wardrobeExpansionRound1` 小节。合并操作本身没有调用模型 API。
>
> **Round-2 贴合修正（0 API）：** 36 草帽透明层整体上移 12px，不再遮眼；37 白板鞋、42 黑板鞋改用原始响应中完整脚踝+鞋+自然阴影的羽化局部补丁，鞋口与鞋底自然包住脚，不再露出旧脚趾。其他 8 件与旧 32 件未变；修正后浏览器 QA 和全量 e2e 再次通过。
>
> **39 号橄榄绿铆钉堆堆靴专属规则：** 它是唯一在裤装之后渲染的鞋履；穿它时不显示任何长裤类下装（自动收起当前长裤、禁用长裤选项），裙子/短裤仍可搭配。换下靴子后长裤恢复可选，其他鞋仍位于裤下。数据由 `pixel_catalog.json` 的 `layerPolicy=above-pants-exclusive` / `garmentType=pants` 驱动。
>
> **B/C 长发前景修正（0 API）：** 新增 `generated_pixel/hair_overlays/{B,C}_hair_foreground.png`，用各底模原生长发像素做成透明前景层，在所有上衣/外套之后、配饰之前绘制，避免共享透明上衣盖住 B/C 的长发。B/C × 11件ready上衣 + 4件外套共30组合逐像素验收通过；A短发无需加层。manifest `foregroundHairFix` 存档。

> **风格优先 v4.0**：推荐先看风格、配色、材质与场合。天气只做底层可行性校验，并在理由末尾简短提一次；正常结果不再显示“天气硬约束”标签或连续天气 tips。

## 快速启动（Windows）

在仓库根目录执行：

```powershell
# 首次：使用主后端已有虚拟环境/配置；未建立时按 backend/README 配置
Test-Path .\backend\.venv\Scripts\python.exe
Copy-Item .\backend\.env.example .\backend\.env   # 首次才需要；填入你自己的模型 key
Set-Location .\outfit_demo
.\start_demo.ps1 -Port 8781
```

或直接：

```powershell
Set-Location .\outfit_demo
..\backend\.venv\Scripts\python.exe -m uvicorn server:app --host 127.0.0.1 --port 8781
```

打开 <http://127.0.0.1:8781/?run=20261220_164028_f9baf5>（仓库内附这份风格优先新结果与新版式拼贴）；从首页输入新的条件会实时生成新 run。需要停止时 `Ctrl+C`。

**费用保护**
- 真人模特 `qwen-image-3.0` 默认接好，但只有你点击“生成真人试穿图”且 run 没有缓存真人图时才请求；本仓库未附新的真人付费图。
- 新推荐只调用 **一次 `qwen3.8-flash` 解析**；同一进程同场景/风格命中意图缓存，重复点击只做本地候选轮换，不再调用模型。不再调用旧的 Qwen 排名。
- 设置 `$env:YIDA_DEMO_ENABLE_REALISTIC='0'` 可禁用真人生成。实际 key 放 `backend/.env`，不会进仓库。
- 只有手动运行 `tests/live_recommendation_matrix.py` 会重新产生 3 次文本解析调用；不要把这个测试接入自动付费流水线。

## 正式网站同源部署（`/outfit-demo/`）

已支持挂载到正式网站同一个域名下的 `/outfit-demo/`，由反向代理转发到仅监听回环的独立 demo进程。完整说明、Nginx配置、所有必须转发路径与费用边界见 **[DEPLOYMENT.md](DEPLOYMENT.md)**；可复制配置在 [deploy/nginx-outfit-demo.conf.example](deploy/nginx-outfit-demo.conf.example)。

生产安全启动（关闭新真人图生成，并关闭在线Qwen解析；本地规则、推荐轮换、配饰、拼贴、换装仍可用）：

```powershell
Set-Location .\outfit_demo
.\start_demo.ps1 -Port 8781 -BasePath '/outfit-demo' -DisableRealistic -DisableLLM
```

- 设置 `YIDA_DEMO_BASE_PATH=/outfit-demo` 后，HTML/JS请求与API返回的图片地址都自动带该前缀；默认不设仍可在根路径本地运行。
- 部署不只需要 `/outfit-demo/api/demo/`、`pixel-catalog.json`、`outputs/`；还要 `static/`、`assets/`、`generated-pixel/`、`pixel-assets/`。推荐一条 `location /outfit-demo/ { proxy_pass http://127.0.0.1:8781/; }` 全覆盖。
- `YIDA_DEMO_ENABLE_REALISTIC=0`：按钮禁用，无缓存POST在调用Provider前返回503；正式网站继续使用原有真人效果图接口。`YIDA_DEMO_ENABLE_LLM=0`：不发文本模型请求，返回`parseModelStatus=rules`。若开启LLM，新文字cache miss会消耗第三方文本额度，必须先由正式网站鉴权/限流/预算控制；demo自身没有鉴权。
- 真实回环代理验证：全部46个浏览器请求都在 `/outfit-demo/` 前缀内，0错误；新推荐走本地规则成功；根路径模式回归通过。详见[DEPLOYMENT.md](DEPLOYMENT.md)。

## 推荐算法改动说明与合并状态

风格、天气、用户需求如何协作、旧问题根因、Qwen实际改了哪些调用、已合并到独立demo与尚未替换正式业务后端的边界，详见 **[docs/RECOMMENDATION_CHANGE_REPORT.md](docs/RECOMMENDATION_CHANGE_REPORT.md)**。

## 这版包含什么

### 1. 风格优先推荐与真实模型校验
- `server.py` 调用 `flex_recommender.AuditedLLMProvider` 通过兼容 chat-completions 端点调用配置的 `qwen3.8-flash`，并在每次新解析保存服务端实际返回的 `response.model`、request id、usage。最终验证3次新解析返回均为 `qwen3.8-flash`。
- `flex_recommender.py` 把软风格映射为标签：酷→街头×复古；职场→利落职场×极简；温柔风→柔甜×极简×松弛休闲。它按整组标签拟合与关键词级偏好评分，不使用单字硬锁，也不把“温柔”限定为粉色。
- 每个新结果包含 `styleAnalysis`（headline、labels、palette、基于实际单品的 summary）。WHY THIS LOOK 先分析轮廓、材质、配色和配饰，再给造型 tips。顶部只保留一个原有天气信息，**不再展示“天气策略”chip、硬约束tips或正常天气警告**。
- 风格优先的底层仍有基本冷暖护栏：严寒约≤3℃/日高≤8℃会限制为保暖外层、长袖、非短裙短裤、暖靴；寒冷最低≤12℃仅排除白色百褶短裙/牛仔短裤等明显短打，允许长款燕麦直筒裙、卡其裤、针织开衫、帆布鞋等继续参与风格搭配；更暖时基本不硬性拦截。显式锁定的薄上衣/短裙始终保留，只在确有冷暖冲突时提示，由其他件补偿。

### 2. 同条件重复生成会变化，不同锁定会带动其余搭配
- 完整推荐不再复用历史运行缓存；只缓存意图解析/天气。每次点击对同一输入按持久化计数推进。
- 候选由完整合规池产生、经MMR多样性精选12套并取前8套轮换；无锁定的全新请求从最高分造型开始，之后每次向前换一套；不同锁定/文字通过稳定哈希跳到不同起点，所以其他位置也会变。
- 实测：北京/深圳/三亚 × 酷/职场/温柔风 × 每组连续4次=36次，9组全部4/4套不同；36/36拼贴成功、正常 warnings 0。
- 同一三亚场景更换7种锁定单品各2次：14/14保留锁定，其余单品产生11种不同组合。

### 3. 配饰开关
- 表单“加入配饰”默认开：选一件与风格相符的耳饰/项链/帽子/发饰，与包袋分开计分；无外套时一般5件，有外套时一般6件。
- 关闭时清空并禁用7个配饰锁定按钮、请求传 `includeAccessories=false`、响应0配饰但保留包袋（4–5件）。
- 离线合成对耳饰左右两片合并成对；项链/帽子/丝带/包使用透明像素图层，白羽绒使用透明像素外套，避免复杂背景导致拼贴失败。

### 4. 单品拼贴新版式（editorial-style-first-v1）
- **有外套**：外套左上 → 上衣右上并排；裤/裙放下一行居中；右列从上到下为配饰 → 包 → 鞋。
- **无外套**：上衣与下装同中轴上下排；右列配饰 → 包 → 鞋。
- **关闭配饰**：右上留白，包在中部右列、鞋在最下；锁定多配饰在右上框内排成一组。
- `collage_layout.py` 的 `compose_editorial` 按原比例 contain 不拉伸，输出768×1024；每个新run保存 `collageLayout` 和 `collageGeometry`。`rebuild_editorial_collages.py` 可本地重组已保存的 style-first 拼贴（零模型调用）。

### 5. 43件衣橱与三底模统一结构
- 08 粉色长袖吊带上衣、19 黑色机车夹克（Qwen生成像素后本地抠透明纹理）、25 奶白 Prada手提包（用户参考照片本地抠图像素化）已替换旧棕卫衣/粉风衣/银包。
- 11件上装、35件服装/包袋在A/B/C下引用同一路径且字节相同；没有按底模烘焙整身衣服。A/B/C仅头脸发型不同，共享胯腿轮廓修正。
- 33–43号新增11件与旧32件合计43/43可换装；每件新增仅一张原始生成响应，经本地抠图后的透明纹理同时用于A/B/C，旧素材/旧catalog条目/旧manifest字段保持不变。
- 还有已修复的白色高领/白衬衫放大、黑色长袖恢复 `Acne Studios STOCKHOLM 1996` 字样、开衫只放大肩臂且袖口对齐手、风衣已替换机车夹克等。
- 原始v3目录只读；本仓库在 `vendor/pixel_dressup_v3` 仅收运行时用到的36个透明原图层、妆容mask与catalog；完整生成/调试资产不作为运行依赖。

## 目录

| 路径 | 用途 |
|---|---|
| `server.py` | FastAPI路由、模型解析与审计、轮换计数、拼贴与真人接口、素材挂载 |
| `DEPLOYMENT.md` / `deploy/` | `/outfit-demo/`同源代理、费用开关、Nginx示例与上线验收 |
| `flex_recommender.py` | 纯本地风格/配色/材质/场合评分、冷暖护栏、MMR多样轮换、风格分析与tips |
| `collage_layout.py` | 新拼贴方位；`rebuild_editorial_collages.py` 本地重组已保存style-first run |
| `realistic_focused.py` | demo自带的真人模特组合sheet/提示词本地依赖，避免依赖主仓库未跟踪文件 |
| `static/` | 原生HTML/CSS/JS：推荐界面、配饰开关、Canvas换装、真人按钮 |
| `data/` | `wardrobe.json` 43件、合并 `pixel_catalog.json`、旋转计数（已重置）、golden标记 |
| `assets/items/` | 43张真实/参考商品图（本地demo输入素材） |
| `generated_pixel/` | 共享透明纹理与底模、manifest；43件游戏用素材（旧32 + 新增11） |
| `vendor/pixel_dressup_v3/` | runtime用原版A透明衣物/饰品层、妆容mask；原始素材不修改 |
| `pixel_generation_review/` | 两件授权生成的原始图、提示、成功记录及历史生成审计（不自动调用） |
| `review/` | 最终精简证据：36次矩阵、锁定/配饰对照、UI实拍、拼贴预览、哈希与费用审计 |
| `tests/live_recommendation_matrix.py` | 可选现场回归，会真实调用3次文本解析；不要在不想产生小额文本费用时运行 |

## 验收证据

- [36次城市×风格×重复矩阵](review/recommendation_flex_matrix.json)：每组4/4不同、冷暖护栏违规0、36/36拼贴成功、实际返回模型均 `qwen3.8-flash`。
- [配饰开关与锁定切换](review/recommendation_flex_accessory_locks.json)：关配饰无配饰仍保留包袋；14次锁定全部保留，11种其余组合。
- [最终UI交互记录](review/recommendation_flex_ui.json) / [界面实拍（配饰开）](review/flex_ui_on.png) / [界面实拍（配饰关）](review/flex_ui_off.png)。
- [有外套拼贴预览](review/collage_layout_preview_with_outer_accessory.png) / [无外套拼贴预览](review/collage_layout_preview_without_outer_accessory.png) / [关闭配饰拼贴预览](review/collage_layout_preview_without_accessory.png)。
- [共享纹理哈希审计](review/shared_garment_geometry/geometry_audit.json)；[历史图像生成费用审计](review/image_generation_cost_audit.json)；[调试文本调用审计](review/recommendation_text_call_audit.json)。
- `review/` 中的runId多数是开发机测试记录，不全部随仓库分发；本仓库附了可直开的UI样例run。重新生成推荐会在本地创建新的 runs/outputs，不进Git。

## 费用透明

- **本轮上线没有新增任何图像生成/真人调用。** 历史成功付费图像19张（16张 qwen-image-2.1-turbo + 3张 qwen-image-3.0）估算约¥2.14，实际第三方账单为准，详[审计](review/image_generation_cost_audit.json)。
- 调试+最终矩阵阶段实际发生51次小型 `qwen3.8-flash` 文本调用（50次运行解析+1次最小路由探针），约28,029 tokens；逐次ID/usage在[文本调用审计](review/recommendation_text_call_audit.json)。文本计费单价以第三方账单为准，不声称零成本。只有用户点击新推荐/手动运行现场测试才会再产生文本费用。

## 局限与后续

- 文本质量依赖 `backend/.env` 对应第三方兼容端点与key；未配置时会降级到规则解析并在响应`parseModelStatus=rules`注明，不会静默假称Qwen成功。
- 本地策略是从32件小衣橱可审计地选款与轮换，不是无限生成新设计；同一条件轮换池8套，循环后会回到首套。强行锁定不合理的薄单品时无法消除全部冷感，只给提示。
- 新式拼贴为透明图层/商品照的本地版式，未用生成模型重绘；图片中的商品图品牌标识属于各自原图。
- 真人模特请求仍会收费且依赖第三方模型可用性；不需要时设 `YIDA_DEMO_ENABLE_REALISTIC=0`。
