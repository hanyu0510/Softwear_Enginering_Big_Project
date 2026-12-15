# 衣搭课堂演示快速启动

第二阶段交付使用独立真实环境、正式 Vue 构建和公共 FastAPI，请使用 [第二阶段真实演示启动手册](phase2/README.md)。以下为第一阶段课程模式的保留说明。

本工具支持源码包解压后直接运行。首次安装需要联网和可用的 Python 3.11–3.13、Node.js 20.19+（20.x 系列）或 22.12+、npm。演示本身使用本地回环，不需要外部模型密钥、在线图片或字体。先把压缩包完整解压到可写目录，保留 `frontend/`、`backend/`、`preview/` 和 `demo/` 的相对位置。

## Windows

在资源管理器双击 `demo/setup-demo.bat`。等待看到 `YIDA:` 和本地凭据文件位置。下次双击 `demo/start-demo.bat`，结束时双击 `demo/stop-demo.bat`。脚本使用 Windows 自带的 PowerShell，批处理仅为当前进程放行脚本执行策略。

也可在项目根目录运行以下命令。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\demo\setup-demo.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\demo\start-demo.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\demo\stop-demo.ps1
```

如果 5173 已被其他项目使用，可在同一个 PowerShell 窗口先设置其他端口，再运行 setup 或 start：

```powershell
$env:YIDA_FRONTEND_PORT = '5174'
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\demo\start-demo.ps1
```

课堂默认仍使用 mock 识图。已安装 Ollama 并下载 `qwen3.5:4b` 时，可显式启用本机 4B 视觉模型；Key 只是 OpenAI 兼容客户端要求的本地占位值：

```powershell
$env:YIDA_FRONTEND_PORT = '5174'
$env:WARDROBE_AI_PROVIDER = 'openai_compatible'
$env:WARDROBE_AI_BASE_URL = 'http://127.0.0.1:11434/v1'
$env:WARDROBE_AI_API_KEY = 'ollama-local'
$env:WARDROBE_AI_MODEL = 'qwen3.5:4b'
$env:WARDROBE_AI_REASONING_EFFORT = 'none'
$env:WARDROBE_AI_UNLOAD_AFTER_REQUEST = 'false'
$env:WARDROBE_AI_TIMEOUT_SECONDS = '360'
$env:WARDROBE_AI_DAILY_LIMIT = '1000'
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\demo\start-demo.ps1
```

## macOS / Linux

在项目根目录运行以下命令。首次初始化时须能用 `python3 -m venv` 创建虚拟环境，某些 Linux 系统需事先具备对应的 `venv` 软件包。

```sh
sh demo/setup-demo.sh
sh demo/start-demo.sh
sh demo/stop-demo.sh
```

## 登录和演示

打开 [本机课堂入口](http://127.0.0.1:5173/#/login)。账号名为「林予」，邮箱为 `lin.yu.course@example.test`，密码由初始化随机生成。只在自己电脑打开 `backend/data/yida-classroom/state/demo-account.json` 读取 `password`。若浏览器曾连接其他衣搭数据库，建议用新的浏览器配置文件或 InPrivate 窗口打开入口。

1. 浏览首页，打开《一件风衣的三种日常》，切换图片、点赞或收藏。预置内容标明课程样本，互动由公共后端保存。
2. 查看九件衣橱单品。选择 `backend/demo_assets/realistic/gray-lounge-set.png` 手动新增浅灰套装，并查看保存后的详情。模拟识图是可选演示，建议由开发态模拟提供，确认写入实际衣橱。
3. 输入「公园野餐拍照」「美拉德」，开启旅行搭配，搜索罗马并选当天。查看独立规则结果及模拟天气。独立服务使用样本衣橱，公共衣橱中新录入的衣物暂未参与推荐。
4. 在「我的」读取真实资料。发帖可现场编辑与预览，发布和公开关联随公共接口联调。

## 启动故障和重置

| 现象 | 操作 |
| --- | --- |
| Python、Node 或 npm 未找到 | 在新终端用 `python --version`（Windows 可用 `py -3 --version`）、`node --version`、`npm --version` 核对本机工具，随后重试初始化。 |
| 安装时出现网络超时 | 恢复 npm/Python 包源连接后重跑初始化，已有课堂数据会保留。依赖按仓库 `backend/requirements.txt` 和 `frontend/package-lock.json` 初始化。 |
| 5173、8002、8010 被占用 | 检查已有应用，使用原目录中的停止脚本关闭自己的衣搭实例，再启动当前副本。脚本不会终止未知端口的进程。 |
| 入口未启动 | 查看本副本 `backend/data/yida-classroom/state/` 中 `supervisor.log` 与对应服务日志。若初始化被强行中断，确认本目录没有启动任务后才可移除 `backend/data/yida-classroom/launch.lock`。 |
| 推荐请求失败 | 可从失败提示手动进入只读样例，或使用源码包中备用 MP4。 |

首次初始化自动启动三个服务，生成本地媒体、独立 SQLite 和课程账号。普通启动使用已有依赖、媒体和数据库。复跑初始化会检查依赖文件是否变化并保留数据。主动重置需要手动运行 Windows `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\demo\setup-demo.ps1 -Reset`，或 macOS / Linux `sh demo/setup-demo.sh --reset`，按提示输入 `RESET`。它会先把这份副本的课堂 `state` 归档在同一忽略目录，再建立新数据；项目正式库和其他副本各自独立。

课堂模式只在开发态显式启用。公共 FastAPI 在 `127.0.0.1:8002`，规则服务在 `127.0.0.1:8010`，Vue 在 `127.0.0.1:5173`。正式构建在 `frontend/` 中执行 `npm run build`。课程资产由仓库已有样本 `preview/assets/` 和 `backend/demo_assets/realistic/` 生成，保存在本机忽略目录。样本来源与 GitHub 分发授权由团队确认后再对外发布。

Windows PowerShell 5.1 已实际验证。macOS/Linux 脚本已完成 Shell 语法检查，尚未在对应原生系统运行。

## 注册验证码升级后的初始化修复

课堂初始化使用本地专用脚本，在固定的 `backend/data/yida-classroom/state/public.sqlite3` 中创建保留账号 `lin.yu.course@example.test`，随后通过真实登录、衣橱接口、刷新和退出验证会话。该 `.test` 地址是离线演示数据，创建时不会标为邮箱已验证。正常注册接口仍要求邮箱验证码，没有新增关闭验证的环境开关。

已有账号会原样保留，脚本不会覆盖密码、昵称或封禁状态，也不会清空数据库。如果初始化曾报 `POST /api/v1/auth/register: HTTP 400, code 40001`，应用修复后重新运行 `demo/setup-demo.bat`，不要使用 `-Reset`。初始化未完成时应重跑 setup，而不是 start；完成后日常使用 start。若出现其他错误，查看最新 supervisor.log 和 public.log。

回归检查：在 backend 目录运行 `.venv\Scripts\python.exe -m pytest tests/test_classroom_seed_account.py tests/test_account_email_codes.py tests/test_account_smtp.py -q -o addopts="" --tb=short`。覆盖演示账号真实登录、公开注册仍要求验证码、重复初始化不覆盖旧数据以及拒绝其他账号/数据库。
