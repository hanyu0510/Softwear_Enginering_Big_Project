# Turbo穿搭可视化与全量素材：组员交接

2026-12-17 已合入 `main`。前端联调请看 [双模型配置](#本次功能与配置) 和 [可视化 API](outfit-visualization-api.md)。

## 测试同学：先完成全量导入

**请务必将仓库`garment/`清单中的全部1,189张单品/商品参考图导入主要测试账号`test@test.com`，不要只导入几件演示衣服。** 互动账号不需要导入这批素材。使用团队测试后端和测试账号，保留其已有衣柜、帖子及互动数据。

这批图片包括995张小红书单品裁图，以及40件Brandy商品的194张展示图；不是1,189款不同商品。鞋133张、包125张、配饰358张，覆盖本轮重点验证的鞋包配饰场景。

同步主分支

```powershell
git fetch origin
git switch main
git pull --ff-only origin main
```

在`backend/`按[现有启动说明](../backend/README.md)安装依赖并启动本地测试后端（下面示例端口8000）。测试账号需要提前注册或由测试环境准备；密码沿用团队私下约定，不在本文或代码里提供。

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

另开终端，仍在`backend/`运行：

```powershell
.\.venv\Scripts\python.exe -m scripts.verify_garment_library
.\.venv\Scripts\python.exe -m scripts.import_team_test_wardrobe --base-url http://127.0.0.1:8000 --email test@test.com
```

密码由脚本交互读取，也可从本机`YIDA_TEST_PASSWORD`环境变量读取，不会写进报告。默认不触发AI识图，也不调用Turbo。只读清单内图片，保留来源分类、颜色与风格；缺少可靠属性时不编造。

完成后必须检查仓库`outfit_visualization_test/team_test_account_import.json`：

- `validImages`必须为**1189**，`failed`必须为**0**。
- `imported + skipped`必须为**1189**。已有同图会跳过，不能只看新增数量判失败。
- 核对`beforeCount`、`afterCount`及`files`中的文件→衣物ID映射。干净账号通常新增1189条；去重命中时以映射和报告为准。
- 再运行一次验证幂等，第二次应`imported=0`、全部跳过，原衣柜和帖子仍存在。
- 进入测试账号衣柜，抽查上装、下装、外套、裙装、鞋、包、帽子、眼镜、首饰和耳机；尤其查看鞋包配饰是否全部导入、分类正确。

默认导入为`pending`。**“已导入”与“可用于推荐”是两个状态**：推荐只读取`confirmed`衣物。请核对图片和属性后确认。若抽查后接受既有自动元数据，可显式执行：

```powershell
.\.venv\Scripts\python.exe -m scripts.import_team_test_wardrobe --email test@test.com --confirm-auto-checked
```

该选项只确认993条自动检查素材，不自动确认194张旧商品实拍和2张已知混入附带单品的裁图（编号28、380）。这196条仍已导入账号，后续逐项核对、抠图和确认；不能为凑推荐数量直接批量冒认。测试至少准备一套已确认的上装＋下装或连衣裙、鞋、包及两类配饰。

## 本次功能与配置

业务链：用户需求/指定单品 → 项目现有Qwen推荐 → 保存推荐ID和版本 → 读取其真实衣物原图 → 用户主动创建示意图任务 → 持久保存结果。切换展示风格保持同一衣物ID集合，不重新推荐。

三种展示类型：

| style | 含义 | 默认实现 |
|---|---|---|
| `PIXEL_AVATAR` | 固定短发Everskies成年角色穿搭 | `HYBRID`，Turbo生成人物，侧边使用原图 |
| `OUTFIT_COLLAGE` | 无人物单品拼贴 | 默认 `COMPOSITION` 免费原图排版，可选 `AI` |
| `REALISTIC_MODEL` | 东亚成年女性模特穿搭 | `HYBRID`，C1固定文字设定，侧边原图 |

新版前端已包含 [接口封装](../frontend/src/api/outfitVisualization.js) 和 [三种风格参数](../frontend/src/visualization.js)。登录后调用 `POST /api/v1/recommendations`，把返回的 `data.id` 和 `data.recommendationVersion` 用作 `recommendationId` 和 `recommendationVersion`。用同一方案切换风格。详见[可视化API文档](outfit-visualization-api.md)。

以下为本项目此前实测的第三方平台配置。仅在后端本机 `backend/.env` 补齐对应行，使用该平台签发且有模型权限的密钥。不要把密钥写入前端、仓库或聊天记录。

```dotenv
LLM_BASE_URL=https://maas.qianwenaiapi.com/compatible-mode/v1
LLM_MODEL=qwen3.8-flash
LLM_API_KEY=替换为本机密钥
LLM_TIMEOUT_SECONDS=20
IMAGE_GENERATION_BASE_URL=https://maas.qianwenaiapi.com/api/v1
IMAGE_GENERATION_API_KEY=
IMAGE_GENERATION_MODEL=qwen-image-2.1-turbo
IMAGE_GENERATION_TIMEOUT_SECONDS=180
VISUALIZATION_WIDTH=768
VISUALIZATION_HEIGHT=1024
VISUALIZATION_DAILY_LIMIT=12
PIXEL_AVATAR_BASE_PATH=
REALISTIC_MODEL_CONSISTENCY=PROMPT
```

图像密钥按 `IMAGE_GENERATION_API_KEY`、`DASHSCOPE_API_KEY` 的顺序读取。两者均为空且文本与图像主机相同时才复用 `LLM_API_KEY`。使用上面的第三方配置时，请确保没有遗留其他平台的密钥。文本密钥留空会使用规则推荐。

保存后重启后端，使用单进程。在 `http://127.0.0.1:8000/docs` 搜索 `/api/v1/outfit/visualizations`。登录后可先查历史或用已确认的本人衣物试原图拼贴，均无需调用 Turbo。像素和真人生成会调用图像服务，遇到超时先查任务状态。

图像端点和Key必须属于同一平台。本次真实实验使用`https://maas.qianwenaiapi.com/api/v1`，现有文本接口为该平台的`/compatible-mode/v1`；使用这个平台时明确设置`IMAGE_GENERATION_BASE_URL`，不要把它的Key转发给官方DashScope。官方Key则使用官方`.env.example`端点。Key继续由各自本机环境提供，仓库不含可用密钥。

## 本轮结果与验收边界

[12张实际对照图及评价](visualization-turbo-results.md)：三份真实推荐，每份固定7件输入，对比像素、AI拼贴、原图拼贴和真人四个实现，共9次Turbo调用＋3张原图合成。

**效果尚未达到全部上线验收。** 像素与真人图有外套、鞋包或配饰遗漏；AI拼贴仍可能变成人物或无头穿着体。9张AI图均记录视觉失败。侧边原图完整不代表中央人物已经穿齐。原图程序拼贴保真较稳定，布局和低清输入仍需改善；学院原图拼贴曾被前景检查拒绝，补蒙版免费完成。三套推荐都选到同一条黑裤，未手工替换制造差异。

C1约束人物设定，不保证每张脸完全相同。C2参考人物此前有换装失败，未改为默认。本次推送不代表这些视觉问题已修复。

## 联调检查

1. 自然语言、指定单品、二者组合三类推荐输入，确认推荐ID、版本及必选项。
2. 同一推荐切换三种style，确认单品集合和原图哈希一致；修改衣物后旧推荐应被拒绝。
3. 检查本人权限、未登录、跨用户、空列表、错误类型、图片不可访问、超参考图限制及任务历史。
4. 逐图检查人物是否穿齐鞋包配饰、叠穿是否正确、是否有替换或虚构单品，区分接口SUCCESS与视觉通过。
5. 重复相同幂等请求应复用任务；免费compose不应增加providerCalls。超时后先查询任务，不盲目重发。

本轮测试报告见`visualization-turbo-validation.md`。仓库包含代码、迁移、Prompt、固定像素角色、素材清单和结果样张；不包含测试账号数据库、Token、Cookie、浏览器快照或本机`.env`。每位测试同学都需执行上述导入流程，克隆图片不会自动出现在账号衣柜中。
