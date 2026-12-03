# 衣搭前端运行与开发

Vue 3、Vite、Vue Router 和 TDesign Mobile Vue。项目使用 Hash 路由与系统字体。第二阶段正式页面接入公共 FastAPI，功能及权限边界见 [功能状态](docs/feature-status.md)。

## 本地开发

使用 Node.js 20.19+（20.x）或 22.12+ 与 npm 9+。从仓库根目录执行：

```sh
cd frontend
npm ci
npm run dev
```

Vite 默认监听 `127.0.0.1:5173`，开发和本地生产预览均将 `/api/v1` 代理到 `127.0.0.1:8002`。完整业务需要公共 FastAPI。请使用与工作分支对应的后端源码、独立 SQLite 路径和独立上传目录。首次启动由公共应用初始化表。开发和预览应使用正式模式 `VITE_COURSE_DEMO=0`。

第二阶段演示使用正式生产构建、真实公共 API、本人衣橱规则推荐以及单独的课堂 SQLite。按 [第二阶段启动手册](../demo/phase2/README.md) 安装依赖、初始化及启动。第一阶段课程工具保留独立规则和有标记的样本，入口见 [第一阶段课堂演示](../demo/README.md)。

## 构建与验收

```powershell
$env:VITE_COURSE_DEMO = '0'
npm.cmd run build
npm.cmd run preview -- --port 4173 --strictPort
```

以上命令在 `frontend/` 下运行。POSIX Shell 可用 `VITE_COURSE_DEMO=0 npm run build`。产物在 `dist/`，预览只监听回环。正式构建关闭课堂推荐、模拟识图入口与课程媒体代理。后端测试应另外安装 `backend/requirements-dev.txt`，在单独的源码副本和新临时库运行，并保留 `preview/assets/` 作为后端信息流测试素材。

浏览器使用同源 `/api/v1`。推荐及衣橱按登录用户隔离，社区附件仅在关联的正常帖子可见时按公共后端授权加载，媒体原图继承服务器的访问限制。公共部署前须完成找回密码的账号所有权验证及素材授权核对。

- [视觉设计规范](docs/design-system.md)
- [前端开发对齐文档增补](docs/frontend-contract-supplement.md)
- [已实现功能与待联调项](docs/feature-status.md)
