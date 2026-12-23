# 穿搭推荐修复说明：风格、天气、用户需求如何共同决策

> 核对基线：2026-12-22 的 `origin/main`（`4925c95`）。这是一份改动原因、设计思路与合并状态说明，不是把设计文档冒充已完成的正式后端集成。

## 一、先说结论：合并到哪里了，没合并什么

### 已经在 `main` 的部分

**独立 demo 的“Qwen 解析意图 + 本地风格优先选款 + 配饰开关 + 多样轮换 + 拼贴”确实已经合并进 `main`。**

- 功能提交：`209a0c5 feat(demo): add standalone 32-piece outfit recommendation app`
- 首次合并：`584415a Merge branch 'feature/standalone-outfit-demo' into main`
- 部署前缀与费用开关：`56c98c4 feat(outfit-demo): support /outfit-demo reverse-proxy deployment`
- 后续 `93ffd98` 把独立 demo 扩到43件衣橱，经 `0f013eb` 合入；**没有改 `flex_recommender.py` 的风格/天气算法**，只改了 `server.py` 注释里的衣橱数量和配套素材/前端。
- 当前远端可直接看到：`outfit_demo/flex_recommender.py`、`outfit_demo/server.py`、`outfit_demo/collage_layout.py`、`outfit_demo/static/app.js`、`outfit_demo/static/index.html`、`outfit_demo/tests/live_recommendation_matrix.py`、`outfit_demo/review/recommendation_flex_matrix.json`。
- `git grep flex_recommender origin/main -- ':!outfit_demo'` 无其他引用；说明它是 demo 专属实现，不应误认为正式业务后端已经调用它。

### 没有合并/没有在生产生效的部分

**没有把 `flex_recommender` 接入正式业务后端，也没有替换正式 `/api/v1/recommendations`。**

- 正式后端 `backend/app/main.py` 仍然用 `from recommendation.providers import ... LLMProvider`、`app.state.recommendation_llm = LLMProvider(...)`；正式 `backend/app/modules/recommendation/router.py` 仍调用共享的 `RecommendationService`/旧 engine。我们改的是 demo 的 `/api/demo/recommend`，不是正式推荐路由。
- 原共享 `recommendation.engine` 没有被我们重写成新算法。`outfit_demo/server.py` 只是在自己的进程里把 `recommendation_prompts.SCENE_PROMPT` 临时指向 `DEMO_SCENE_PROMPT`，并用自己的 `generate_flexible` 走新流程；不会改磁盘原库，也不会影响正式服务进程。
- 最新正式前端的 `frontend/src/views/FittingRoomView.vue` 已接入虚拟试衣间，`frontend/src/api/fittingRoom.js` 也指向 `/outfit-demo/`，但有上线门禁：
  - `enabled = import.meta.env.DEV && import.meta.env.VITE_FITTING_FREE === '1'`，正式生产构建默认 `false`；
  - `safe = llmEnabled === false && realisticEnabled === false`，只有 demo 两个收费开关都关才允许动态推荐；
  - 因此即使开发机打开 `VITE_FITTING_FREE=1`，按当前前端代码条件走的也是 **本地规则解析**，而不是在线 Qwen；生产环境则默认不启用该 demo 推荐入口。
- 所以：“大模型帮我穿搭”的**修复代码已进 main**，但“正式线上用户已经通过我们修的 Qwen 链路获得推荐”**还没有**。下一步若要推向正式站，需要做正式后端适配或获批启用带鉴权/限额的 demo，不应把仓库里有文件等同于线上已生效。

## 二、旧推荐为什么会出现那些问题

### 1. 固定衣服后，其余位置总是一样

旧 `recommendation/engine.py` 对每类单品只取规则分前4件，再按固定顺序做笛卡尔组合，到前300套就截断。返回给模型精排的基本是同一小撮模板；包、配饰通常还是追加列表第一件。用户锁一件，只保证那件出现在组合中，不会让其他类别探索新搭配，所以看起来“一件锁死，全身不变”。

### 2. 温柔风总是粉吊带白裙，选择空间太窄

- Qwen 实际给出的颜色是空数组，并不是模型把“温柔”误判成粉色；是后续本地规则更喜欢粉甜/白裙类。
- 旧解析只压成单一 `sweet`；执行层缺少“温柔=柔甜+极简+松弛休闲”的多标签理解，`minimal/formal` 等关键词也容易漏；配饰/包又固定取首位。
- 旧 Qwen 精排只看到 Top10 高度重复模板，即使模型理解中文，也没有多少可选的风格表达。

### 3. 天冷仍推短裙，模型理由还会自相矛盾

旧天气只占软评分约0.25，冷只会让部分模板“带外套”，没有排除露腿薄款；也允许冷天吊带单穿靠模板配外套。给模型精排的提示不够落到硬约束，模型可能选一个高规则分模板，再补“深圳冷但可搭连裤袜”式理由。问题是**推荐决策和解释分离**，不是简单提示词不够严厉。

### 4. 同条件重复点击，永远一套

旧 `ensure_recommend_cache` 会直接复用旧整套结果，而不是只复用意图理解。即便候选有变化，用户也不一定看到。

### 5. 第一次修复的过头：变成了天气推荐器

第一轮 v3 把问题修得太偏天气：冷天大量限制厚外层/高帮靴，理由和 UI 连续堆“天气策略、硬约束、保暖规则”。用户指出红框全是天气，风格只剩两个标签。这是真实的第二次设计缺陷。

**v4 原则回到：风格、配色、材质、场合优先；天气是可行性和舒适度护栏，不是整套造型的主题。** 后文均是 v4 行为。

## 三、最终方案：Qwen负责理解，本地策略负责有约束的选择和解释

### 请求主链路（独立 demo）

```text
POST /api/demo/recommend
  请求：sceneText, styleText, city, date, locks[], includeAccessories
   ↓
① 校验与锁定识别（用户显式锁定 + 文本里明确提到的衣名）
   ↓
② parse_user_request：Qwen文本解析软意图，按 scene/style/model/prompt 缓存
   ↓
③ read_weather：取城市日期天气，按(city,date)缓存；失败不影响推荐
   ↓
④ generate_flexible：先做克制冷暖资格校验；再按风格/场景/天气等打分；产生全部合规组合
   ↓
⑤ diverse_shortlist：只在接近最优的候选里做多样性精选12套
   ↓
⑥ rotation_pick：从精选池前8套按持久化计数轮换；不同锁定/请求哈希跳不同起点
   ↓
⑦ style_analysis / build_reason / style_tips：基于真实选中单品生成风格解释与造型建议
   ↓
⑧ compose_editorial：本地合成新排布拼贴；保存 run.json / collage.png；只把图片URL按部署前缀返回
```

### 1. 修改模型调用：保留真实来源，Qwen只做它擅长的“理解”

文件：`outfit_demo/flex_recommender.py` 的 `AuditedLLMProvider`、`DEMO_SCENE_PROMPT`；`outfit_demo/server.py` 的 `make_llm`、`parse_user_request`。

- 仍是调用已配置的 OpenAI 兼容 chat-completions 端点，模型 `qwen3.8-flash`；`temperature=0.2`、JSON object、Qwen 时 `enable_thinking=False`、该解析请求失败不自动重试（`attempts=1`），避免重复扣费。
- **新增审计**：原 `LLMProvider._json` 只取 JSON 内容；`AuditedLLMProvider` 保存服务端返回的真实 `response.model`、`id`、`usage`、耗时。历史最终矩阵3次新解析均真实返回 `qwen3.8-flash`。仅配置写这个名字不算证明。
- **系统提示词重写**：告诉 Qwen 用户文本只是数据，只解析意图、不决定天气、不锁单品；明确场景、正式度/步行量、风格标签、颜色是可选的软偏好；无法确认就空数组。温柔/柔和 → `sweet, minimal, casual` 且**不把颜色擅自限成粉/白**；酷/街头 → `street, vintage`；甜酷可加 sweet；职场/通勤/干练 → `formal, minimal`；运动 → `sporty`。允许一个词跨多标签。
- 本地 `enrich_parsed` 用明确关键词表补宽标签、清掉无依据的 color 低置信项；不把任何软形容词直接变成某件衣服的硬锁。用户明确写“今天想穿棕色皮夹克”仍由锁定识别保留为硬条件。
- 新路由**不再调用旧 Qwen 排名**。模型输出只作为偏好输入；最终入选、冷暖资格与解释来自可审计本地代码。不是“模型没用”，而是避免拿退化候选让它当替罪羊，也避免天气/理由矛盾与额外一轮模型费用。
- 缓存：`parse_user_request` 按 scene/style/model/prompt/LLM开关 哈希缓存，同进程同意图只解析一次；新文字才会发新请求。`YIDA_DEMO_ENABLE_LLM=0` 时直接本地规则解析，响应 `parseModelStatus=rules`、审计 `responseModel:null`，零文本模型调用。
- 费用失败语义：模型未配置/失败会注明并降级；不会静默假称 Qwen 成功。模型不可用时只是少一些软理解，不是没有推荐。

### 2. 风格：不再是一个词命中就全站甜/粉

文件：`flex_recommender.py` 的 `style_fit / style_bonus / mood_affinity / flex_item_score` 及配饰过滤。

- **整组标签拟合**而不是只看交集是否存在：
  - `precision = 交集数 / 单品标签数`，`coverage = 交集数 / 用户想要的标签数`；
  - `fit = 0.6*precision + 0.4*coverage`；
  - 单品加分 `0.22*(fit-0.72)`，整身再取平均。只有半个泛标签擦边的单品不会靠一个宽泛 `vintage` 就冒充很酷。
- **关键词级风格微调**：
  - 想要 street：有 street 的 +0.06；没要 sweet 却只有甜标签的 −0.04；
  - 想要 formal：明确 formal +0.05。
  - 它修正的是标签集合的重叠，不是硬编码“酷必须黑色”或“温柔必须粉”。
- **原风格/场景评分仍保留**：`item_score/candidate_score` 继续计算，加入风格拟合和情绪微调，而不是完全丢掉既有衣橱字段。软风格永远不是必须某一件。
- **配饰跟随风格**：默认开时从耳饰/项链/帽子/发饰中最多选1件；纯 street/vintage 要求 `style_fit≥0.6`，其他≥0.4，无合适才用低风险一件。例如酷偏黑珠项链，职场更易珍珠/银吊坠/贝雷帽，温柔更易柔色耳饰/银吊坠/丝带；不是随便堆一件。包袋仍独立计分。
- **温柔风要有多样表达**：三亚/深圳可同时出现蓝针织+米色开衫+白裤、白高领+棕皮夹克+牛仔、粉吊带+白裙+针织等不同答案；不是每个温柔都复刻粉白。

### 3. 天气：只做“明显不合理”的护栏与最后一句辅助说明

文件：`weather_policy / allowed_for_weather / audit_outfit`；UI `app.js`。

最终 v4 按最低/最高温与降水给出天气档：严寒（最低≤3或最高≤8）、寒冷（最低≤12）、微凉（最低≤17）、热（最高≥30），否则暖/舒适；降水概率≥60%时适当要求外层。**硬资格只加在受冷场景，而且只拦明显不合理的薄款；其他档基本交回风格评分。**

| 天气档 | 对“未被用户锁定的可选单品”的护栏 |
|---|---|
| 严寒 ≤3/≤8℃ | 外层暖度≥4；上装长袖/针织≥3；下装暖长款≥3且非短裙短裤；鞋暖度≥4 |
| 寒冷 最低≤12℃ | 外层暖度≥3；上装≥3；下装暖度≥2且非白色百褶短裙/牛仔短裤；鞋≥2。允许长直筒裙、白阔腿裤、卡其工装裤、米色开衫、皮质夹克、玛丽珍、帆布鞋继续参与 |
| 微凉/热/舒适 | 基本不再额外禁款；由原有场景/天气软评分、风格和厚薄需求选，避免“所有16℃三亚都强制外套/长裤” |
| 降雨≥60% | 在不冷不热时优先考虑外层；仅有需要时给简短实用性提示 |

**用户需求优先于自动护栏**：
- 用户锁定的薄上衣、短裙、鞋永远保留，不会偷偷换掉。
- 若锁定件与受冷护栏冲突，只在 `audit_outfit` 给简短提醒，其余可选位置用更暖的层补偿（例如锁薄上衣，冷天可为它优先匹配厚外层、非短下装，风格软分中给补偿件小幅加权）。显式锁定的异常最多提示，不谎言“推荐完全适合户外久站”。
- 与风格/场景的排序原则：硬锁 > 极寒/受冷的明显可行性护栏 > 风格/配色/材质/场合审美 > 温暖档的舒适偏好 > 多样性。

**呈现降噪**（`static/app.js` 与 `build_reason`）：
- 顶部只保留一个原有天气信息；删“天气策略 · 保暖规则已启用”chip、删硬约束tips、删正常结果的天气警告。
- 理由先讲「用户风格→识别到的审美语言→单品轮廓/材质/配色/配饰」，末尾最多一句天气如何用实际选中的外层/长下装保持合理。
- `style_tips` 只给造型建议（材质对比、领线/垂顺、唯一配饰收尾等），不再复述天气规则。
- `styleAnalysis`结构化输出 `requested/tags/labels/headline/palette/summary`，UI显示风格分析；解释由实际选中名称/颜色/材质生成，不是空泛模板，也由本地确定性生成，不再额外花一次模型调用。
- 天气查询失败/没填城市不阻断；提示本次不参考天气，让风格与场合照常工作。

### 4. 多样性：先守住质量，再让“同需求下一次不同”

文件：`generate_flexible / diverse_shortlist / rotation_pick / normalized_request_key`；`server.py` 的轮换持久化。

- 取消旧每类Top4与前300截断；在合规衣橱上枚举合法完整组合，不限300。修复时32件衣橱深圳温柔有144套；43件扩展后候选数会更多，需另跑矩阵确认，不把144当当前常量。
- 评分排序后，MMR式多样性精选：只考虑最优分差≤0.10的候选；对重复使用的核心件按1.0、包0.55、配饰0.45惩罚，罚项 `0.023*reuse`，避免“为不同而牺牲太多好看”。
- 轮换只取精选池前8套。全新无锁请求从首选开始，同一正常请求每次点击 `attempt+1` 前进一格；不同锁定/文字/配饰开关通过完整请求哈希跳不同偏移。**固定的那件不动，其余类别由候选池重新搭配**，不是纯随机。
- 计数落盘 `data/recommendation_rotation.json`，每次读取后原子替换；交付时应为 `{}`。注意后来 main 曾带入旧测试计数，`56c98c4` 已清回 `{}` 且之后不再用旧 count 初始化；你实际点出新结果后才增长。
- 完整推荐不复用旧run缓存；仅文本解析/天气可缓存。轮换池8次一循环，不是无限随机。

### 5. 配饰开关、拼贴与新发布约束

- 请求 `includeAccessories` 默认true，开时加最多一件风格兼容配饰；false不再整套复用会含配饰的旧结果，响应0配饰但保留包袋。关时前端清掉并禁用配饰锁；API若同时关闭并硬锁配饰返回400。
- 拼贴文本/图层：耳饰左右两片合并一对；项链/帽子/丝带/包用透明像素层，白羽绒用其透明像素外套，避免真人商品照复杂背景让整个拼贴失败。
- 版式 v1：有外套时外套左上/上衣右上/下装下一行居中，右列配饰→包→鞋；无外套时上衣与下装居中列上下；关配饰右上留白且鞋仍在最下。`collageLayout=editorial-style-first-v1`，每run有 `collageGeometry`。
- 部署：`YIDA_DEMO_BASE_PATH=/outfit-demo` 支持同源前缀；`YIDA_DEMO_ENABLE_REALISTIC=0`关闭新真人图生成；`YIDA_DEMO_ENABLE_LLM=0`关闭在线文本解析。细节 `outfit_demo/DEPLOYMENT.md`。

## 四、接口字段：前端怎么知道最终到底走了什么

`POST /api/demo/recommend`（本地`/api/demo/recommend`，正式前缀 `/outfit-demo/api/demo/recommend`）核心字段：

| 字段 | 含义 |
|---|---|
| `request` | 原始场景/风格/城市/日期/锁定/配饰开关 |
| `items` | 实际推荐单品，含名称、类别、颜色、材质、暖度、`image_url`等 |
| `parsed` | Qwen/规则解析后的场景、属性、风格标签等；`styleAnalysis`是界面用的风格说明 |
| `parseModelStatus` | `qwen` 或 `rules`；`modelStatus=style_policy`表示本地选款而非旧Qwen排名 |
| `parseAudit` | requestedModel、服务端真实responseModel、responseId、usage、elapsedMs、cacheHit、llmEnabled |
| `weather` / `weatherPolicy` | 天气原始值及最终档位/守恒字段；用于审计，不是UI重复硬标语 |
| `reason` / `tips` | 风格先行的理由、造型建议；tips不再塞天气规则 |
| `selectionRotation` | 本次是第几次、选在8套候选池的哪个索引、偏移等，可解释重复为何变化 |
| `candidateCount` / `shortlistCount` | 合规候选总数与MMR精选数，证实不再限旧300/Top10 |
| `includeAccessories` / `collageUrl` / `collageLayout` / `collageGeometry` | 开关、新式拼贴与布局校验 |
| `warnings` | 模型降级、关LLM、锁定与受冷冲突等真实提示；正常不应有“天气硬约束”刷屏 |

配置响应 `GET /api/demo/bootstrap`、`GET /api/demo/health` 返回 `llmEnabled`、`realisticEnabled`、`publicBasePath`。前者关闭时新建议的 `parseModelStatus` 应为`rules`，`parseAudit.responseModel=null`；如果仍是`qwen`或真实responseModel非空，就不能声称在线模型关闭。

## 五、验证证据与演进时间线

在修复时32件衣橱、配饰开的现场矩阵：北京/深圳/三亚 × 酷/职场/温柔风 × 每组连续4次=36次。日期2026-12-21，天气北京−9.1~1.3℃、深圳5.0~15.3℃、三亚16.1~23.5℃。结果：

- 9组全部4/4套互不相同；正常 `warnings` 0；
- 明显不合理的冷暖护栏违规0；36/36拼贴成功；
- 3次新Qwen解析实际响应模型全为`qwen3.8-flash`，其余命中意图缓存；实际文字 tokens等见审计；
- 同三亚场景更换7种锁定各2次=14次，14/14保留锁定，其余单品11种不同组合；
- 配饰关跨三地0配饰保留包，真实UI请求体false；显式冲突400；
- 最终真实UI浏览器加载/点击/toggle通过，拼贴/游戏素材可达；
- 后来 `/outfit-demo/` 回环反向代理测试46个浏览器请求全在前缀内，0错误；本地规则推荐成功、收费接口关闭。此轮零模型调用。

证据文件（均在 `outfit_demo/review/`）：

- `recommendation_flex_matrix.json`：每次runId/单品/天气/风格分析/模型元数据。
- `recommendation_flex_accessory_locks.json`：配饰与锁定对照。
- `recommendation_flex_ui.json`、`flex_ui_on.png`、`flex_ui_off.png`：实拍与请求记录。
- `recommendation_text_call_audit.json`：调试/矩阵累计实际调用ID与tokens（当时统计51次含1探针、28,029 tokens；这是历史调试成本，不是新的授权或固定价格）。
- `image_generation_cost_audit.json`：历史图像生成审计；修复推荐没有新增图像调用，费用以第三方账单为准。
- `proxy-prefix-check.json`、`proxy-prefix-ui.json`、`proxy-prefix-ui.png`：部署开关与前缀验证。

**版本脉络**

1. `engine.py`旧模板退化→诊断根因；实连`qwen3.8-flash`做最小探针并保存真实响应模型。
2. `flex-weather-anchor-v3.x`：扩候选、硬天气护栏、风格多标签、轮换、配饰开关；解决冷天短裙与固定结果，但UI/理由天气过重。
3. 用户批评“天气平台”→ `style-first-four-v4.0-20261220`：放回风格优先，冷天护栏收窄，去天气chip/tips/正常警告，新理由与拼贴版式。**当前main采用此算法。**
4. `56c98c4`：部署前缀、禁LLM/真人的安全开关；独立demo成本边界明确。
5. 其他人随后合入43件扩展/前端虚拟试衣间：未改变本算法的核心规则；43件的矩阵未按原始报告重跑，相关历史数量要区分。

## 六、上线前还欠哪一座桥

若产品目标是“正式用户在正式站得到这条Qwen风格推荐”，当前还不够，建议按此顺序：

1. **产品选择路线**：A. 在正式后端落地同样风格优先引擎/适配器（长期更稳）；B. 独立demo作为正式服务子路径，经鉴权网关接入（更快，但需补正式账号/预算/监控/并发部署）。
2. **数据接口适配**：正式用户衣橱不是demo JSON；`generate_flexible`需要正式catalog字段、owner/visibility、锁定权限、可用状态；输出需适配正式推荐记录/历史契约，不能直接读演示衣橱冒充。
3. **模型与费用治理**：用正式环境模型配置（不要硬编码key）；每请求最多一次解析、总预算/并发、输入长限、失败降级已具备demo版；正式网关需登录鉴权、限流、日志与额度告警。`llmEnabled=true`需要明确批准，因为新文字会产生调用。
4. **前端放开**：当前 `frontend/src/api/fittingRoom.js` 的 DEV+safe门禁只允许离线本地规则demo。若接在线Qwen，需要把`canRecommend`条件改为正式接口的经授权能力，而不是把`llmEnabled=false`门禁当永久配置；接正式后端则改base和响应适配。
5. **再验收**：43件（或正式衣橱规模）下重新跑三地×三风格重复矩阵、锁/配饰/无钥匙降级/天气冲突/成本审计及真实浏览器；旧32件的36次结果只作算法回归依据，不当作新衣橱的保证。

在此之前，最准确的状态描述是：**“修复后的Qwen风格推荐已在main的独立outfit_demo中实现并验证，可作为可运行demo/整合蓝本；正式线上推荐链路尚未替换。”**
