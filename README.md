<p align="center">
  <img src="frontend/src/assets/yida-mark.svg" alt="YIDA Logo" width="120" />
</p>

<h1 align="center">衣搭 YIDA</h1>

<p align="center">
  面向日常与旅行场景的 <strong>智能衣橱管理、AI 穿搭推荐与社区互动平台</strong><br/>
  响应式 Web 设计，同时适配桌面端与移动端浏览器
</p>

## 界面预览

### 1. 社区首页与穿搭推荐

| 社区首页（瀑布流推荐） | 穿搭推荐工作台 |
| :---: | :---: |
| ![社区首页](docs/readme/home.jpg) | ![穿搭推荐](docs/readme/recommend.jpg) |

### 2. 穿搭可视化效果总览

![穿搭可视化效果总览](docs/assets/visualization-turbo/overview.jpg)

### 3. 运营管理工作台

![管理端运营洞察](docs/readme/admin-insights.jpg)

## 核心功能模块

### 用户端
- **穿搭首页与社区**：瀑布流浏览穿搭与求助笔记，支持话题标签筛选、点赞、收藏、评论及楼中楼回复、关注、可见范围控制（公开 / 互关可见 / 仅自己可见）与站内通知。
- **个人衣橱与智能识图**：支持单品上传、分类整理（上衣、下装、外套、裙装、鞋履、包袋、配饰等）、属性编辑、相似单品查重、心愿衣橱以及批量 AI 识图确认入库。
- **穿搭推荐与试衣间**：结合个人衣橱、风格偏好、出行城市实时天气与场合需求生成穿搭方案，支持推荐理由解释、历史记录、好评/差评反馈及穿搭可视化示意图。
- **私信互动**：支持双人私信会话、发送文字 / 图片 / 分享帖子、陌生人会话确认、消息已读及拉黑屏蔽。
- **账号与隐私安全**：支持邮箱验证码注册、登录会话自动轮换、找回/修改密码、换绑邮箱，以及关注 / 粉丝 / 收藏 / 点赞列表的独立隐私开关。

### 管理端（Web 运营管理工作台）
- **数据总览**：查看平台核心指标、待处理举报与近期运行动态。
- **举报审核与内容管理**：按对象类型区分处置文案（帖子下架/驳回、评论删除/忽略、用户封禁/忽略），支持重复举报批量处置、主动下架、误下架恢复及精选帖子推荐。
- **用户治理**：支持用户检索、封禁与解封，封禁后立即吊销在线会话并拦截登录。
- **运营洞察**：维护运营主打推荐话题（`featured_tags`），展示社区自然热门标签、穿搭推荐好评率与全站衣橱品类结构占比。
- **审计日志**：记录全链路管理操作，支持按类型与关键词筛选并导出 CSV。
- **管理员账号与权限（RBAC）**：区分超级管理员（`super_admin`）与普通管理员（`admin`），支持管理员账号新增、启停、密码重置与个人改密。

## 技术栈

- **前端（`frontend/`）**：Vue 3（3.5）、Vite（8）、Vue Router（4）、TDesign Mobile Vue，统一采用 YIDA 樱花粉与深梅紫视觉风格，兼容桌面端与移动端（含 Android 浏览器 CSS 目标兼容）。
- **后端（`backend/`）**：Python 3.12、FastAPI、SQLAlchemy 2、SQLite，统一托管公共业务接口与认证体系。
- **推荐与可视化**：独立推荐引擎（规则 + 天气 + 可选大模型增强）与穿搭可视化方案生成模块；同时提供 `outfit_demo/` 独立演示应用。
- **数据库规模**：共 6 大业务域（账号与安全、社区与互动、私信、衣橱与智能识图、穿搭推荐、管理端与运营），累计 39 张数据表。

## 目录结构

```text
yida-team/
├── frontend/          # Vue 3 响应式前端（含用户端与管理端工作台）
├── backend/           # FastAPI 统一后端服务
│   ├── app/
│   │   ├── api.py     # 统一路由注册入口
│   │   ├── core/      # 公共配置、数据库、安全与认证依赖
│   │   └── modules/   # 业务模块：account / wardrobe / community / messages / recommendation / visualization / admin
│   ├── recommendation/# 推荐核心实现、天气与测试集
│   ├── sql/           # 数据库建表脚本
│   └── tests/         # 后端单元与集成测试
├── outfit_demo/       # 独立穿搭推荐演示应用
├── demo/              # 课堂演示初始化与启停说明
├── garment/           # 示例商品图片与统一索引
├── deploy/            # 部署相关配置
└── docs/              # 接口契约、功能说明、交接文档与界面预览图
```

## 本地启动

### 1. 启动后端（默认端口 `8002`）

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

- 接口文档：<http://127.0.0.1:8002/docs>
- 健康检查：<http://127.0.0.1:8002/health>

### 2. 启动前端（默认端口 `5173`）

```bash
cd frontend
npm install
npm run dev
```

打开浏览器访问 <http://127.0.0.1:5173> 即可体验用户端与管理端页面。

### 3. 运行测试

```bash
# 后端测试
cd backend && pytest

# 前端测试
cd frontend && npm test
```

## 相关文档

- [开发对齐文档](衣搭_开发对齐文档.md)
- [后端运行与模块说明](backend/README.md)
- [前端运行与开发](frontend/README.md)
- [课堂演示初始化、启动和停止](demo/README.md)
- [商品图片与统一索引](garment/README.md)
- [Turbo 三种穿搭示意图与全量导入说明](docs/turbo-visualization-team-handoff.md)
- [三种展示类型效果对照与已知问题](docs/visualization-turbo-results.md)
