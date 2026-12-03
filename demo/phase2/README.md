# 衣搭第二阶段真实演示启动手册

本目录负责第二阶段本机演示。使用正式 Vue 构建与公共 FastAPI。真实登录、衣橱、社区、推荐、套装及个人互动均写入本副本的独立 SQLite。默认回环端口为后端 8005、预览 4180。第一阶段课堂工具保留原有体系。

## 首次准备

建议使用短且可写的源码路径，准备 Python 3.11–3.13、Node.js 20.19+ 或 22.12+ 及 npm。验收环境为 Windows、Python 3.13.4、Node.js 24.14.1、npm 11.11.0。首次下载依赖需要包源连接。请保留 `frontend/`、`backend/`、`preview/` 和 `demo/`，使用没有 `backend/.env` 的干净源码副本。默认数据目录为 `backend/data/yida-phase2/`。

从仓库根目录运行一次。

```powershell
python -m venv backend/data/phase2-venv
& 'backend/data/phase2-venv/Scripts/python.exe' -m pip install -r backend/requirements.txt
npm.cmd --prefix frontend ci --no-audit --no-fund
$env:VITE_COURSE_DEMO = '0'
npm.cmd --prefix frontend run build
```

macOS/Linux 可用 `python3`、虚拟环境的 `bin/python` 和 `npm`。正式构建可使用 `VITE_COURSE_DEMO=0 npm --prefix frontend run build`。

## 启动、初始化与恢复

终端一启动后端。

```powershell
& 'backend/data/phase2-venv/Scripts/python.exe' demo/phase2/serve.py
```

公共应用启动时初始化新库与上传目录。浏览器打开 [后端健康检查](http://127.0.0.1:8005/health)，应见 `status: ok`。终端二执行初始化，随后启动前端预览。

```powershell
& 'backend/data/phase2-venv/Scripts/python.exe' demo/phase2/seed.py
$env:YIDA_PHASE2_API_PORT = '8005'
$env:VITE_COURSE_DEMO = '0'
npm.cmd --prefix frontend run preview -- --config ../demo/phase2/preview.mjs
```

从新浏览器配置文件或 InPrivate 打开 [正式课堂入口](http://127.0.0.1:4180/#/login)。林予邮箱为 `linyu.phase2@example.test`，周屿和许禾也可用于互动。随机合成账号保存在本机忽略目录的 `backend/data/yida-phase2/course-accounts.local.json`。只在自己电脑查看，截图和报告中避免展示账号文件。不同端口可能共享同一主机的刷新 Cookie，两个账号应使用独立浏览器配置文件或分别登录退出。

按两终端的 Ctrl+C 可停止服务，重新运行启动和预览命令即可恢复。重复执行 `seed.py` 会保留已经完成的课堂数据。如果首次播种中途失败，保留失败实例和日志，给 `serve.py` 与 `seed.py` 使用同一个新的空 `--state` 目录重新初始化。旧目录由持有人单独留档。仓库的正式数据、历史演示和其他实例的数据目录各自独立。

如端口占用，Windows 可执行 `Get-NetTCPConnection -State Listen -LocalPort 8005,4180` 查看所有者。可以调整后端 `--port` 和 `--frontend-port`，运行播种时传相同 `--port`，预览设置相同 `YIDA_PHASE2_API_PORT` 并加 `--port` 指定相同前端端口。后端和代理均拒绝使用为原验收服务保留的 8002。启动后再用实际端口检查健康。

## 课堂范围

开场用林予登录，从衣橱搜索及体检进入真实规则推荐。输入「周末城市散步，要走很多路」「极简 米白深蓝」，锁定一件本人衣物再生成并保存。以社区多图、跨账号回复及个人通知展示真实关联。素材使用仓库已有课堂样例，公开分发权利需另行确认。

服务脚本只监听回环，关闭实时天气、模型与识图。第二阶段演示不需要任何真实密钥。工程在公开部署前仍须补齐找回密码的账号所有权验证，并核对素材许可。联调与发布边界见 [前端功能状态](../../frontend/docs/feature-status.md)。
