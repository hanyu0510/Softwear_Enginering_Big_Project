# 真实穿搭推荐：本机测试

本页使用公共 FastAPI、真实账号、真实用户衣橱和 Open-Meteo 天气。推荐记录与账号、衣橱共用 `DATABASE_URL` 指向的 SQLite 文件。旧的 `python -m recommendation.api` 是独立课堂演示入口，不用于本测试。

## 启动

在 PowerShell 中，从本仓库的 `backend` 目录运行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe run.py
```

打开 <http://127.0.0.1:8002/debug/recommendation>。`.env` 已被 Git 忽略。程序只监听本机 `127.0.0.1`。

1. 页面默认使用本机开发身份 `dev:reco_test`，无须注册登录。点“一键准备测试衣橱”，创建四件明确标记的测试衣物；重复点击不会重复添加。
2. 搜索城市，例如“上海”“成都”“纽约”或 `Rome`，必要时填国家代码 `CN`、`US`、`IT`，点击结果并查询天气。
3. 填场景与风格，点“预览 AI 解析”或“生成穿搭”。结果会标注 `generated` 或 `rule_based`。未选城市仍可生成无天气规则推荐，并明确提示。
4. 如需验证**自己上传的衣服**，展开页面底部“可选”区域上传照片，或填入已有账号的 Bearer Token。切换真实 Token 后，一键测试衣橱按钮禁用，避免把测试衣物加入真实账号。

城市搜索使用 Open-Meteo 全球地理编码，不依赖苏州、北京样本列表。中文城市名优先以拼音检索，并按城市级别、人口和原名过滤同名村落、岛屿等地点；例如“上海”只显示上海市，“青岛”可找到山东青岛市。旅行日期支持今天起 14 天内；超范围天气接口返回 `50301`，推荐则明确降级。天气 `forecast=true`，`observedAt` 是取得预报的时间，并非现场气象站的实测时间。

## 启用 Qwen Flash

按 [百炼官方价格表](https://help.aliyun.com/zh/model-studio/model-pricing)，旧 `qwen-flash` 在北京地域已无新人免费额度。当前默认模型 `qwen3.8-flash` 有 100 万 Token 新人额度，超额价格为输入 ¥0.8／百万 Token、输出 ¥2.7／百万 Token。实际免费余量以所用平台的控制台为准；使用前开启“免费额度用完即停”。

在本机 `.env` 中填：

```dotenv
LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
LLM_MODEL=qwen3.8-flash
LLM_API_KEY=你的百炼通用API_Key
LLM_TIMEOUT_SECONDS=20
```

重新启动后端。Key 留空时场景与风格使用本地常见词解析，搭配使用规则评分；模型或天气失败也会明确降级。测试页不会接收或显示 Key。推荐模块只向模型发送有限的衣物名称与标签，不发送图片、登录凭据或私人图片 URL。Qwen 识图属于衣橱模块的后续联调，不在本页自动启用。

如果 Key 是在[千问AI平台的 API Keys 页面](https://platform.qianwenai.com/docs/api-reference/preparation/api-key)创建，而非阿里云百炼控制台创建，则使用该页面**按量付费**区域的 Key，并将 `LLM_BASE_URL` 改为 `https://maas.qianwenaiapi.com/compatible-mode/v1`。Token Plan 的 Key 和地址只用于对应订阅，不用于此后端测试。两种平台的 Key 与 Base URL 不要混用；本机 `backend/.env` 已可单独覆盖仓库示例中的默认地址。千问AI平台的免费额度须在其[权益页面](https://platform.qianwenai.com/docs/resources/free-quota)查看并开启用尽即停。

## 接口与边界

公共接口沿用对齐文档 §5.5 的八条 `/api/v1` 路径。`GET /cities` 返回 `om_...` 城市 ID；不要沿用旧课堂模拟数据的 `city_suzhou`。由于账号资料尚无可信的当前城市字段，本页要求用户主动选择城市，并把选择的日期作为 `destination`＋`travelDate` 传入。未选城市时 `weather=null`。正式前端接入时，前端负责人需提供城市选择入口，或与账号负责人协商持久化当前城市。

推荐候选只来自衣橱 `list_recommendation_candidates`：当前身份已确认、未删除的衣物，以及在选择 `owned_and_wish` 时仍公开可用的心愿单品。默认测试身份仅用于本机 `APP_ENV=development`；正式账号测试请切换真实 Token。推荐记录与 `saved_outfits` 不同：后者只保存用户明确收藏的套装。

生成和“换一套”的 `POST` 请求可附带 `Idempotency-Key` 请求头（8–100 位字母、数字、`_` 或 `-`）。客户端对同一次提交的重试应复用同一个 Key；服务端会返回已生成的原推荐，避免网络超时后重复保存。正在处理的请求返回 `40902`，Key 被用于不同内容时返回 `40903`。前端已自动保存并复用未确认提交的 Key。生成时场景解析和天气查询并行，各外部步骤限时约 7 秒；模型或天气超时后按规则降级。
