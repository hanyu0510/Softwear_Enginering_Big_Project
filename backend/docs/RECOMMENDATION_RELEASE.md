# 穿搭推荐联调版变更说明（2026-12-02）

## 本次改动

- 公共 FastAPI 注册推荐模块，沿用统一账号身份和 `/api/v1` 响应格式；推荐记录、反馈与账号和衣橱共用 `DATABASE_URL` 所指的 SQLite 文件。
- 推荐候选读取当前用户已确认的真实衣物；选择 `owned_and_wish` 时可加入符合衣橱权限规则的心愿单品。推荐历史、详情、换一套、锁定单品和反馈可在公共服务中使用。
- 城市搜索和按日期天气改用 Open-Meteo；中文地名支持拼音检索，同名结果按城市级别和人口筛选。天气预报仅支持今天起 14 天内，超出范围返回 `50301`。
- 可配置 Qwen Flash 解析场景、风格并参与候选精排。模型不可用时明确显示规则回退原因；低置信度提示仅在场景或风格字段需要核对时出现。
- 新增开发专用 `/debug/recommendation` 页面，可搜索城市、查询天气、创建独立测试衣橱、上传衣物、预览解析、生成并查看推荐；也可用真实账号 Bearer Token 测试。
- 新增 `pypinyin==0.55.0` 依赖，以及天气、模型地址、模型名称、超时和 Key 的环境配置项。Key 只应放在被 Git 忽略的 `backend/.env`。

## 端口与接口公约

- **端口未更改**：`backend/run.py` 仍监听 `127.0.0.1:8002`；团队公共 Uvicorn 命令仍可按 `backend/README.md` 使用 8000。前端开发端口 5173 未改。旧独立推荐课堂服务的 8010 不是本次公共服务端口。
- **路径和统一公约未更改**：仍使用 `/api/v1`、Bearer 身份、`code/message/data/requestId` 响应，并实现对齐文档 §5.5 的八条路径：`GET /cities`、`GET /weather`、`POST /recommend/scene-parse`、`POST /recommendations`、`GET /recommendations`、`GET /recommendations/{id}`、`POST /recommendations/{id}/regenerate`、`PUT /recommendations/{id}/feedback`。
- **实际数据来源已更改**：城市 ID 为 Open-Meteo 的 `om_...`，不再接受课堂样本 `city_suzhou`。天气为预报，`observedAt` 表示取得预报的时间。前端应让用户从 `/cities` 选择城市，并传 `destination` 和 `travelDate`；未选城市时推荐的 `weather` 为 `null`。

## 本机运行与当前边界

从 `backend/` 安装 `requirements.txt`，按 [本机测试步骤](RECOMMENDATION_LOCAL.md)配置 `.env` 并运行 `python run.py`，打开 `http://127.0.0.1:8002/debug/recommendation`。生产环境不会提供此调试页。

当前 Qwen 接入用于文本场景/风格解析与基于衣物元数据的推荐；图片自动识别仍由衣橱模块后续接入，当前推荐不会把衣物图片发送给模型。账号资料尚无可靠当前城市字段，因此天气需要用户主动选城。
