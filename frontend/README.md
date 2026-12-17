# 衣搭前端运行与开发

第四阶段分支为 `feature/frontend-phase4`，IV-3 按 B5 `c155346f14b511521aa197884f611f35b75c97df` 对齐。使用 Vue 3、Vite、Vue Router 和公共 FastAPI。普通用户端使用独立的 `.yida` 样式作用域，管理端保留独立登录与权限。[功能状态](docs/feature-status.md)

Windows 已验证 Python 3.13.4、Node.js 24.14.1、npm 11.11.0。前端依赖按锁文件安装。建议组员用同一工具版本开始联调。

## IV-3 体验与检查

普通用户的起点为 `/#/home`。游客可以关闭登录窗口浏览公开帖子，受保护操作会请求登录。登录后可在「我」中编辑资料及隐私，查看作品、点赞与收藏。桌面端从侧栏进入通知与私信，手机端使用顶部入口。衣橱内可切换已保存穿搭和心愿衣橱，右上角管理菜单提供批量操作和衣橱短片。

开发时设置 `VITE_COURSE_DEMO=0` 和独立的 `YIDA_API_PORT`。运行 `npm.cmd test` 检查接口边界、媒体保护、危险写入门控和拼贴位置，运行 `npm.cmd run build` 检查生产产物。正式前端无需启动设计原型。不要向仓库添加测试账号、邮箱验证码、令牌、数据库或用户上传的文件。

## 启动公共后端

在仓库根目录打开 PowerShell。下列命令使用独立的 SQLite 和文件目录。首次启动时应用创建所需数据表，后续启动读取同一目录已有数据。

```powershell
Set-Location backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

$yidaDataPath = Join-Path (Get-Location) 'data/phase4-local'
New-Item -Path $yidaDataPath -ItemType Directory -Force | Out-Null
$env:DATABASE_URL = 'sqlite:///' + (Join-Path $yidaDataPath 'yida.sqlite3').Replace('\', '/')
$env:UPLOAD_DIR = Join-Path $yidaDataPath 'uploads'
$env:APP_ENV = 'production'
$env:ACCOUNT_TEST_PAGE = 'false'
$env:ACCOUNT_COOKIE_SECURE = 'false'
$env:ACCOUNT_ALLOWED_ORIGINS = 'http://127.0.0.1:5173,http://127.0.0.1:4173'
$env:WARDROBE_AI_PROVIDER = 'disabled'
$env:LLM_API_KEY = ''
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 18162
```

使用干净检出时无需创建 `.env`。如果本机已有 `backend/.env`，请检查其中的 Key 仍为空，并保留原环境的数据路径。此处 `APP_ENV=production` 用于关闭开发调试功能，服务仍只绑定回环地址。后端就绪后，`GET /health` 返回 200。 [本机健康检查](http://127.0.0.1:18162/health)

天气服务缺失或不可用时，可继续使用日常规则推荐。若本轮只需要离线天气预报，后端启动前可设置 `$env:WEATHER_BASE_URL = 'http://127.0.0.1:1'`，预报请求留在回环。城市搜索另有后端地理编码调用，离线流程无需点击在线搜索。普通衣橱、手动添加、规则推荐、社区和个人中心均使用项目 API。视觉供应商停用时，页面显示真实不可用状态并保留手动添加入口。需要真实模型、城市或天气联调时，由相应负责人提供授权和配置。

## 启动前端

在仓库根目录另开 PowerShell。

```powershell
Set-Location frontend
node --version
npm.cmd --version
npm.cmd ci
$env:VITE_COURSE_DEMO = '0'
$env:YIDA_API_PORT = '18162'
npm.cmd run dev -- --host 127.0.0.1 --strictPort
```

前端默认地址为 `127.0.0.1:5173`。开发服务器和生产预览均把同源 `/api/v1` 转发至 `127.0.0.1:18162`。使用与 `ACCOUNT_ALLOWED_ORIGINS` 一致的主机名和端口。如未设置 `YIDA_API_PORT`，代理兼容默认 8002。第四阶段必须按上文设置独立端口。使用该数据库已有的授权账号登录，或在邮件服务可用时从「创建账号」完成邮箱验证，注册完成后以该邮箱登录。新账号可以先手动加入上装、下装或鞋，再尝试日常规则推荐。 [用户端](http://127.0.0.1:5173/#/home)

管理端使用单独的账号与会话。管理员由团队管理负责人通过安全渠道提供。确需初始化新建的隔离管理库时，由获授权的负责人在 `backend/` 中沿用上文的 `DATABASE_URL`，设置 `YIDA_ADMIN_USERNAME`、`YIDA_ADMIN_ROLE`（`admin` 或 `super_admin`），再运行 `.\.venv\Scripts\python.exe -m app.modules.admin.seed`。请使用脚本的交互密码提示，避免把密码写入命令或文件。同名账号保持原密码。 [管理端登录](http://127.0.0.1:5173/#/admin/login)

## 本机生产构建

在 `frontend/` 中运行。构建产物位于 `dist/`，预览仍需要同一个 18162 后端。

```powershell
$env:VITE_COURSE_DEMO = '0'
$env:YIDA_API_PORT = '18162'
npm.cmd test
npm.cmd run build
npm.cmd run preview -- --port 4173 --strictPort
```

用普通账号检查衣橱、规则推荐、社区、个人中心，以及管理端登录页。正式产物关闭课堂推荐和模拟识图入口。第四阶段的注册、找回、换绑使用邮箱验证码。公开部署仍需完成真实邮件投递、管理员及会话验收、资源授权和正式运行配置核对。 [生产预览](http://127.0.0.1:4173/#/home) · [功能与限制](docs/feature-status.md)

## 常见问题与停止

| 现象 | 处理 |
| --- | --- |
| 前端有页面但请求返回 502 | 先检查 18162 的 `/health`。直接运行省略端口的 uvicorn 常用默认 8000，仓库 Vite 代理按 YIDA_API_PORT 选择回环端口。 |
| 写请求返回来源不允许 | 核对地址栏和 `ACCOUNT_ALLOWED_ORIGINS`，统一使用 `127.0.0.1`。换前端端口时同步更新白名单并重启后端。 |
| `npm` 被 PowerShell 执行策略阻止 | 在 Windows 使用 `npm.cmd`；Python 直接使用 `.venv\Scripts\python.exe`。 |
| 端口已占用或登录后出现空衣橱 | 先确认正在使用的服务和数据目录。保留历史演示进程及数据库。使用原先的数据时，启动必须指向其 SQLite、上传和头像目录。 |
| 规则推荐提示缺少可用衣物 | 手动保存本人衣物后再试。真实视觉及天气受配置影响，服务不可用时使用页面提供的说明和降级入口。 |
| 获取验证码返回 503 | 请联系账号负责人确认 SMTP 和验证码服务。全新空库无法在此状态注册，不能跳过验证。 |

先在前端终端按 `Ctrl+C`，再停止后端终端。重启保留 `backend/data/phase4-local/`，包括 SQLite、上传和生成的头像。备份时停止后端后复制整个目录。重新创建独立环境时选择新的目录名。

[功能状态](docs/feature-status.md) · [视觉设计规范](docs/design-system.md) · [接口对齐增补](docs/frontend-contract-supplement.md) · [第二阶段课堂演示](../demo/phase2/README.md)
