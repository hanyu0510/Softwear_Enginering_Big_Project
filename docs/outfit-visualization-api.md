# 穿搭可视化接口与运行交接

2026-12-13 交接更新，遵循《衣搭_开发对齐文档.md》。本轮仅修改后端、测试和交接文档，正式 Vue 页面未修改。补充需求优先：**先保存推荐方案，再可视化；默认 Turbo；C1/C2 真实对照后再决定默认方案**。

## 业务链与版本

Stage 1 复用现有 `POST /api/v1/recommendations`，保留实际已配置的 `qwen3.8-flash` 及原调用、筛选、排序逻辑，不按材料中的泛称改模型。支持自然语言、仅必选单品、自然语言＋必选单品；必选字段沿用 `locked_items:[{source:"owned",id:"item_..."}]`。

推荐生成及详情响应向后兼容地新增：

| 字段 | 含义 |
|---|---|
| recommendationVersion | `rec-v1-内容哈希`，保存的方案版本 |
| outfitDescription | 已确定衣物属性、原始需求/风格、理由、穿着说明、叠穿关系、必选ID的结构化快照 |
| wearingInstructions | 按已知类别保存穿着位置；未明确的配饰位置不推测 |
| layering | 有外套及内搭时的类别层次；不编造扣合、塞衣角等细节 |
| requiredItemIds | Stage 1 保存的本人必选衣物 ID |

这些字段在保存方案时确定，不另发文本模型请求。`unspecifiedDetails` 明示未确定细节。旧推荐缺列时以原快照及请求推导可确定内容。Stage 2 只读取本人已保存方案和其中的真实衣物，**不重新推荐、不读取整个衣柜作为图像输入**。切换风格、重新生成、免费排版都不调用文本推荐。

修改单品组合后，应重新请求原推荐接口，取得新推荐 ID/版本；不能将旧任务绑定到另一套衣物。原图文件关联或名称、类别、颜色、材质、图案改变时拒绝陈旧推荐。每次任务保存本次输入图片 SHA256，缓存也包含原图内容版本。图像失败不会使推荐记录失效。

## 新增接口

统一前缀 `/api/v1`；身份复用 `Authorization: Bearer <access token>`，外层复用 `{code,message,data,requestId}`。本地 `dev:` 身份只适用于既有开发配置，正式使用登录会话。

| Method | 路径 | 行为 |
|---|---|---|
| POST | `/outfit/visualizations` | 创建或复用本人任务，HTTP202 |
| GET | `/outfit/visualizations/{taskId}` | 查询真实任务状态，HTTP200 |
| GET | `/outfit/visualizations?page=1&pageSize=20` | 本人历史，pageSize≤100 |
| POST | `/outfit/visualizations/{taskId}/compose` | 免费重排已保存的 HYBRID 人物和原始单品，HTTP200 |

### 创建与重新生成

```http
POST /api/v1/outfit/visualizations
Authorization: Bearer <本次登录token>
Idempotency-Key: outfit-preview-click-0001
Content-Type: application/json

{
  "recommendationId": "rec_91473d38548a47289ffe",
  "recommendationVersion": "rec-v1-e14f8dc348b68bf9f68f6c9b",
  "style": "REALISTIC_MODEL",
  "implementation": "HYBRID",
  "modelConsistency": "PROMPT",
  "forceRegenerate": false
}
```

该推荐 ID 来自本地测试库，其他部署必须使用自己的真实 ID。Bearer 占位符不是可用凭据。完整实际请求、返回、Prompt 和输入哈希保存在实验目录 `turbo_experiment_manifest.json`。

| 请求字段 | 必填/默认 | 约束 |
|---|---|---|
| recommendationId | **必需** | 本人保存的推荐；语法层兼容旧字段，但仅传garmentIds的独立生成请求返回HTTP400 |
| recommendationVersion | 可选 | 与当前保存版本不一致返回409；建议传入 |
| garmentIds | 可选 | 仅作一致性校验，集合必须等于推荐全部衣物，不能为空、重复或超过10个 |
| style | 必填 | `PIXEL_AVATAR` / `OUTFIT_COLLAGE` / `REALISTIC_MODEL` |
| implementation | 可选 | 拼贴默认`COMPOSITION`，像素/真人默认`HYBRID`；显式`AI`可作完整图生成对照 |
| forceRegenerate | false | true必须带新的Idempotency-Key；同一次网络重试复用旧key |
| modelConsistency | 服务端默认`PROMPT` | 仅真人：C1=`PROMPT`，C2=`REFERENCE` |
| modelReferenceFileId | 可选 | 仅真人，本人经原上传接口上传的固定模特图；单独传入隐含REFERENCE；不能与PROMPT并用 |
| avatarReferenceFileId | 可选 | 仅像素，本人上传的独立基础角色图；省略读取服务端固定配置 |
| subjectMasks | {} | 仅选中衣物ID作为key；值为3～100个归一化[x,y]前景多边形顶点，复杂背景程序拼贴需要 |

COMPOSITION仅支持拼贴；HYBRID仅支持像素/真人。未知字段、非法枚举和蒙版返回参数错误。不得从客户端指定模型或任意服务器路径、远程图片地址。

**固定身份输入**：像素必须使用独立初始化角色（本次官方Everskies基础资源），不能将商品照片模特直接像素化。真人C2使用独立生成的虚构22～25岁东亚成年女性，黑色长直发、正面全身、白色摄影棚。人物参考只约束身份/姿势，模板明确要求替换其基础服装。人物图占用模型10张参考中的1张，因此像素/C2最多9件衣物；C1最多10件。不静默丢弃。无人物参考配置时返回503。平铺和无人物衣物图同样支持，业务不绑定品牌。

当前真实实验C2第三组未替换基础服装，单次Pro也未修复，**因此默认保留PROMPT/C1**。C2仍可显式使用，不自动升级Pro。

### 任务响应、状态和历史

以下是字段结构示例，字符串占位只解释字段，不是运行记录；真实数据见上述manifest及本地接口。

```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "taskId": "viz_任务编号",
    "recommendationId": "rec_已保存方案",
    "recommendationVersion": "rec-v1-方案指纹",
    "recommendationSnapshot": {
      "recommendationVersion": "rec-v1-方案指纹",
      "outfitDescription": {"garments": [], "sceneText": "原需求", "styleText": "原风格", "reason": "原推荐理由", "wearingInstructions": [], "layering": [], "requiredItemIds": [], "unspecifiedDetails": []},
      "wearingInstructions": [], "layering": [], "requiredItemIds": []
    },
    "inputImageHashes": {"item_衣物编号": "原图SHA256"},
    "garmentIds": ["item_衣物编号"],
    "style": "REALISTIC_MODEL", "implementation": "HYBRID",
    "modelConsistency": "PROMPT", "modelReference": null, "avatarReference": null,
    "status": "PENDING", "imageUrl": null, "subjectImageUrl": null,
    "model": "qwen-image-2.1-turbo", "promptVersion": "v3-模板及布局指纹",
    "prompt": "实际发送的完整Prompt", "durationMs": null,
    "createdAt": "ISO8601", "finishedAt": null,
    "providerCalls": 0, "providerRequestId": null, "usage": null,
    "actualCostCNY": null, "error": null, "reused": false
  },
  "requestId": "req_请求编号"
}
```

- 状态：`PENDING → PROCESSING → SUCCESS / FAILED`。缓存命中可直接返回终态；创建多`reused`字段。历史data为`{list,total,page,pageSize}`，每条结构与详情一致。
- SUCCESS的imageUrl是项目持久化私有`/api/v1/uploads/{fileId}`；HYBRID另返回保存的中央人物`subjectImageUrl`。结果经项目存储保存，可重启后访问，不把模型24小时临时URL作为长期结果。
- modelReference/avatarReference如存在，包含`fileId,name,sha256,source`；SHA256就是参考资源内容版本，不返回本机路径。不同用户任务、文件隔离。
- durationMs是原任务处理实测毫秒，不含排队；providerCalls是已预留/尝试的图像调用数，超时也计入，不能作为实际扣款证明。usage保留上游可获得字段。
- AI的actualCostCNY在未取得账单时为null，程序合成为0；标价估算需单独展示，不将null视为0。
- 失败时error为`{code,message}`，imageUrl为空。读取失败任务本身仍返回HTTP200。
- **SUCCESS只说明有效图片生成并保存，不保证换装正确**。人工视觉评价单独记录在实验CSV/manifest的visualReviewStatus/manualReviewNote；不伪造自动保真分数或将人工标记冒充后端检测结果。

### 缓存、幂等与免费重新排版

Idempotency-Key为8～100位字母/数字/下划线/短横线。同一次点击及网络重试必须复用相同key，不同请求使用同key返回409。普通请求缓存包括当前用户、推荐ID/版本、衣物ID/属性与图片哈希、风格/实现、模型及端点、Prompt版本、分辨率、蒙版、固定角色/模特SHA256。不同推荐ID即使选中同样衣物也不串任务关联。数据库唯一约束合并重复并发。失败也复用；只有明确重新生成且新key才再次尝试，不自动重试超时或自动切Pro。

免费 `POST /outfit/visualizations/{taskId}/compose` 只接受本人SUCCESS且有subjectImageUrl的HYBRID任务。复用已有中央人物，核验原始衣物哈希，重新安排侧边原图、白边及按类别的曲线箭头；不调用推荐/图像API。保留旧生成文件、原durationMs/providerCalls，更新imageUrl，并在usage增加`composition_version,layout_duration_ms,layout_api_calls:0`。免费排版不能修复中央人物穿错衣服。

## 错误约定

| HTTP / code | 情况 |
|---|---|
| 401 / 40101 | 未登录或会话失效 |
| 404 / 40401 | 推荐、衣物、任务、参考文件不存在或不属于本人 |
| 400 / 40001 | 缺推荐、ID集合冲突、未确认衣物、原图不可读、超参考限制、force缺key |
| 422 / 40001 | 无效枚举、空/重复列表、未知字段、非法蒙版 |
| 409 / 40901 | 方案版本/原图关联/属性变化、幂等key冲突、不能免费排版的任务 |
| 429 / 42901 | 本人等待中任务过多 |
| 503 / 50302 | 固定角色/真人参考配置缺失或无效 |

执行期GET返回FAILED和下列error.code：`PROVIDER_NOT_CONFIGURED`、`PROVIDER_AUTH`、`PROVIDER_MODEL_UNAVAILABLE`、`PROVIDER_BALANCE`、`PROVIDER_RATE_LIMIT`、`PROVIDER_TIMEOUT`、`PROVIDER_NETWORK`、`PROVIDER_REJECTED`、`PROVIDER_INVALID_RESPONSE`、`IMAGE_DOWNLOAD_FAILED`、`REFERENCE_UNAVAILABLE`、`REFERENCE_INVALID`、`REFERENCE_LIMIT`、`MODEL_UNSUPPORTED`、`AVATAR_REFERENCE_REQUIRED`、`AVATAR_REFERENCE_UNAVAILABLE`、`RECOMMENDATION_CHANGED`、`COMPOSITION_MASK_REQUIRED`、`COMPOSITION_MASK_INVALID`、`DAILY_LIMIT`、`INTERRUPTED`、`INTERNAL_ERROR`。执行期固定像素/真人身份参考不可见或哈希改变均使用AVATAR_REFERENCE_UNAVAILABLE（沿用同一身份输入校验器）。错误不泄露Key、token或上游完整响应。

## 前端交接顺序（正式页面未修改）

1. 原`/auth/login`取得Bearer，原`/items`和上传/确认接口管理本人衣物。
2. 原`POST /recommendations`传需求、locked_items、wardrobeScope=owned；保存返回的id/version。包含wish单品的方案不能做本次真实衣柜可视化。
3. 用户主动点生成，调用新增POST，带recommendationId/version、style及幂等key。推荐本身不自动生成图片。
4. 每2秒GET详情，逐渐延长至5秒；退出页面停止轮询。等待超时不能自动新建收费任务。
5. SUCCESS后fetch imageUrl带Bearer，转blob/object URL给img，卸载释放URL；普通img标签不能附加Authorization。不向前端暴露API Key。
6. 切换风格仅使用同recommendationId新建可视化，不重新推荐。用户点重新生成时forceRegenerate=true且使用新key。
7. 历史接口只返回本人任务，保留原推荐关联。单品组合有修改时先取得新推荐方案，再生成新图。

## API配置与已核实限制

独立图像配置：默认`IMAGE_GENERATION_MODEL=qwen-image-2.1-turbo`、`VISUALIZATION_WIDTH=768`、`VISUALIZATION_HEIGHT=1024`、`REALISTIC_MODEL_CONSISTENCY=PROMPT`、超时180秒、n=1。高质量备选Pro只由服务端明确配置，未实现自动升级。

Key优先`IMAGE_GENERATION_API_KEY`、`DASHSCOPE_API_KEY`，图像/文本域名匹配才回退现有`LLM_API_KEY`。本次实际复用原Key，显式图像地址`https://maas.qianwenaiapi.com/api/v1`；原生路径`/services/aigc/multimodal-generation/generation`，不用OpenAI兼容文本格式。不要将平台不匹配的Key自动发给另一域名。

2026-12-12核实：[官方API](https://help.aliyun.com/zh/model-studio/qwen-image-generation-and-editing-api-reference)、[Turbo能力与价格](https://help.aliyun.com/zh/model-studio/qwen-image-2-1-turbo)、[当前配置平台Turbo](https://www.qianwenai.com/models/qwen-image-2.1-turbo)。2.1系列最多10张参考；服务支持JPG/PNG/WEBP输入，单张≤10MB、边长≤8000、长短边比≤10；768×1024实测有效。服务端将私有原图转Data URL，不传localhost。同步原生请求使用input.messages及parameters(size,n,prompt_extend,watermark)；不发送2.1不支持的negative_prompt，将限制并入Prompt。本服务通过本地任务封装同步调用。结果临时URL24小时，立即下载持久化；下载拒绝私网/非HTTPS地址和重定向。

2026-12-12记录的参考标价为Turbo0.10元/张、Pro0.25元/张，当时资料限流120RPM；这些是历史参考，当前账户价格、额度和限制需以其平台为准。本地串行worker控制并发，无自动重试。平台具体业务空间、账户地域、余额、免费额度与实际账单无法从本次响应可靠确认，不冒称已核实。

## 数据、迁移与部署边界

复用SQLite、UploadedFile、persist_image和鉴权。新增outfit_visualizations/outfit_visualization_requests；在OutfitStore原outfits表幂等增加nullable visualization_plan列并使用显式INSERT列名，旧数据保留。图像表增量列含avatar_reference/model_reference/recommendation_version/recommendation_snapshot/subject_file_id。应用inspect/PRAGMA检查后ALTER，是实际幂等升级路径。`backend/sql/migrations/20261212_*.sql`为交接参考，勿在已升级库反复手工执行ALTER脚本。

仅单个uvicorn进程、单图像worker；不要加--workers。原子认领PENDING，重启恢复等待任务；PROCESSING标INTERRUPTED，避免未知平台结果重复付费。未引入Redis/消息队列。高可用多进程恢复不在此轻量实现内。

程序合成保留原宽高比，只裁去空白边；复杂模特实拍要求人工前景蒙版或后续可靠分割接口，当前不是通用自动抠图。本批有背景/皮肤残留；平铺、透明或干净白底输入更适合。未训练、未运行本地GPU。

`POST /items`仅新增可选verifyStatus(pending/confirmed，默认confirmed)，旧请求行为不变。导入未知属性用pending；沿用原PATCH/confirm。仓库现提供1189张参考图片与统一清单；克隆不会自动写入账号，测试同学需按全量导入说明执行。默认pending；明确接受自动元数据后才确认对应素材，不把自动检查冒充人工验收。

## 启动、复现及真实结果

以 [组员交接说明](turbo-visualization-team-handoff.md) 为当前入口，含启动、平台配置、测试账号全量导入和确认流程。所有新脚本的数据与实验目录都定位在当前仓库内，不依赖开发者电脑盘符或其他课程目录。

在backend/运行以下免费校验：

```powershell
.\.venv\Scripts\python.exe -m scripts.verify_garment_library
.\.venv\Scripts\python.exe -m scripts.import_team_test_wardrobe --email test@test.com
```

需要重新做付费实验时，`python -m scripts.run_three_style_materials_round --phase prepare` 先在独立开发库准备素材并调用文本推荐；确认其计划后，显式运行 `--phase generate` 才提交最多9次Turbo任务。该独立实验不登录团队真实测试账号。不要通过删除账本重新计费；它不是常规测试启动步骤。

2026-12-13的 [12张实际对照](visualization-turbo-results.md) 包含像素、AI拼贴、原图程序拼贴和真人C1。三份推荐均保留相同版本、衣物ID及原图用于风格切换。原图拼贴3张完整；9张AI图存在单品遗漏、错误呈现或款式替换，均标记视觉失败。侧卡完整不等于人物穿齐。

旧Pro、Turbo C1/C2和标准模特实验保留在开发者本地历史目录，未把账号数据库、原始凭证或浏览器快照上传。当前仓库只发布经过筛选的结果样张和不含凭证的测量信息。程序检查、导入集成验证与回归结果见 [验证报告](visualization-turbo-validation.md)。

## 固定短发像素角色

内置 `backend/app/modules/visualization/assets/pixel_avatar_default.png`：深色偏分齐下巴短发、透明背景；基础背心和短裤仅为初始化底装，换装时必须替换。空PIXEL_AVATAR_BASE_PATH使用该素材，显式路径和本人avatarReferenceFileId仍可覆盖。角色哈希与Prompt内容进入缓存，避免误用旧角色结果。

素材由独立Everskies基础角色通过图像工具制作，来源和生成方式见assets/README.md，不使用商品照片中的模特身份。2026-12-13三套换装已真实调用Turbo：短发与基本角色保留，但未穿齐全部选品，且风格偏平滑插画，尚不能声称像素风质量通过。
