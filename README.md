# 衣搭

衣搭是一款面向日常穿搭的响应式网页应用。第一阶段已完成邮箱认证、个人衣橱与社区基础互动，并提供课堂独立规则推荐与模拟识图。

## 平台功能

- **穿搭首页**：浏览带图片的穿搭内容，获得日常搭配灵感。
- **我的衣橱**：添加衣物并按类别整理，查看自己的衣物清单。
- **穿搭推荐**：浏览由上衣、下装、鞋包等单品组成的示例搭配。
- **社区互动**：支持点赞、帖子收藏及评论，个人收藏列表待联调。

## 运行与交接

- [课堂演示初始化、启动和停止](demo/README.md)
- [前端运行与开发](frontend/README.md)
- [第一阶段功能边界与待联调项](frontend/docs/feature-status.md)
- [Turbo三种穿搭示意图与测试同学全量导入说明（1,189张）](docs/turbo-visualization-team-handoff.md)
- [商品图片与统一索引](garment/README.md)
- [三种展示类型的实际效果对照与已知问题](docs/visualization-turbo-results.md)

## 技术栈与代码目录

- `frontend/`：Vue 3、Vite、Vue Router 和 TDesign Mobile Vue，负责界面和交互。
- `backend/`：Python、FastAPI 和 SQLite，提供公共业务接口及独立推荐服务。
