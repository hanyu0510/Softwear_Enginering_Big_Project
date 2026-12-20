# 部署到正式网站：`/outfit-demo/` 同源反向代理

代码已支持挂载前缀。正式网站仍然访问自己的 `/api/v1/`；穿搭 demo 作为独立 Python 进程只监听 `127.0.0.1:8781`，由正式网站网关公开到 **`/outfit-demo/`**。浏览器视角全部同源，不需要 CORS。

## 1. 启动 demo 进程

Linux（在仓库根目录）：

```bash
cd outfit_demo
YIDA_DEMO_BASE_PATH=/outfit-demo \
YIDA_DEMO_ENABLE_REALISTIC=0 \
YIDA_DEMO_ENABLE_LLM=0 \
../backend/.venv/bin/python -m uvicorn server:app --host 127.0.0.1 --port 8781 --workers 1
```

Windows / PowerShell：

```powershell
Set-Location .\outfit_demo
.\start_demo.ps1 -Port 8781 -BasePath '/outfit-demo' -DisableRealistic -DisableLLM
# 如果已确定接受在线文本模型费用，可把 -DisableLLM 去掉，或设 YIDA_DEMO_ENABLE_LLM=1
```

- `YIDA_DEMO_BASE_PATH=/outfit-demo`：让 HTML、JS请求、API返回的图片地址都带公开前缀。默认不设时仍是根路径本地demo。
- `YIDA_DEMO_ENABLE_REALISTIC=0`：**新真人图生成关闭**。UI按钮禁用；没有缓存的新请求返回 HTTP 503，在调用图像 Provider 之前就结束，不会自动重试扣费。已有缓存文件仍可读取。
- `YIDA_DEMO_ENABLE_LLM=0`：**在线 Qwen 意图解析关闭**。改为本地规则/风格引擎选款，仍保留轮换、配饰开关、拼贴、换装；响应的 `parseModelStatus` 为 `rules`、`parseAudit.responseModel/responseId` 为 `null`，不消耗文本模型额度。不设该变量时默认开启。
- 使用 `--workers 1`。解析缓存、并发锁、轮换计数为单进程内存/本地文件设计；多 worker 可能产生重复付费解析或不一致轮换。
- 不要直接公开 8781；后端只绑定回环地址，由正式网关访问。

## 2. Nginx 配置示例

仓库内可复制文件：[deploy/nginx-outfit-demo.conf.example](deploy/nginx-outfit-demo.conf.example)。

关键点：

```nginx
location = /outfit-demo { return 308 /outfit-demo/; }

location /outfit-demo/ {
    # 末尾的 / 很重要：转发前去掉公开前缀 /outfit-demo/。
    proxy_pass http://127.0.0.1:8781/;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_read_timeout 180s; # Qwen解析偶尔较慢；纯换装/静态资源无需额外等待
}
```

**必须转发的不只是一个API。** 只列 `/api/demo/`、`pixel-catalog.json`、`outputs/` 不够，页面还要以下资源。最省事是像上面一样用一条 `/outfit-demo/` 全部转给demo，或网关白名单同时包含：

| 公开路径 | 内容 |
|---|---|
| `/outfit-demo/` | 原生demo页面（HTML注入正确base） |
| `/outfit-demo/static/` | `app.js`、样式 |
| `/outfit-demo/api/demo/` | `bootstrap`、`recommend`、`run/{id}`、`realistic`、`health` |
| `/outfit-demo/pixel-catalog.json` | 换装图层目录 |
| `/outfit-demo/assets/` | 32件单品图、首页装饰图 |
| `/outfit-demo/generated-pixel/` | A/B/C底模、共享透明纹理 |
| `/outfit-demo/pixel-assets/` | 原版透明衣物层、饰品、妆容mask（服务端挂载为 `vendor/.../assets`） |
| `/outfit-demo/outputs/` | 新生成的拼贴/（如启用）真人图 |
| `/outfit-demo/pixel-review/` | 可选的授权生成原始图审阅；若不希望公开可单独404，主流程不依赖它 |

应用将拼贴/图片 URL 返回为例如 `/outfit-demo/outputs/<id>/collage.png`，前端也按 base 处理所有 API、商品图、像素层和真实图请求。**反向代理必须去掉前缀**再转发（`proxy_pass .../;`）；不要保留 `/outfit-demo/` 传给只注册了根路由的 uvicorn。

## 3. 费用/额度边界（请部署同学确认）

| 访问/动作 | 是否可能产生模型费用 | 说明 |
|---|---|---|
| 静态页、pixel-catalog、底模/衣物素材、换装 | 否 | 全在浏览器本地合成，不发模型请求 |
| `GET /api/demo/bootstrap`、`GET /api/demo/run/{id}`、`GET /api/demo/health` | 否 | 只读本地数据/文件 |
| `POST /api/demo/recommend`，`YIDA_DEMO_ENABLE_LLM=0` | 否（本demo文本/图像模型） | 本地规则解析；若填了城市/日期仍可能查询实时天气接口（非大模型/图像生成；其独立额度取决于天气服务） |
| `POST /api/demo/recommend`，`YIDA_DEMO_ENABLE_LLM=1` | **是，文本模型** | 相同进程内同场景/风格命中缓存不重复；新文字/首次 input cache miss 最多发一次 `qwen3.8-flash`。恶意刷不同文字会持续消耗第三方文本额度 |
| `POST /api/demo/realistic`，`YIDA_DEMO_ENABLE_REALISTIC=0` | 否新费用 | 新生成返回503；已有缓存可读。正式网站继续用原真人效果图接口，不走本接口 |
| `POST /api/demo/realistic`，`YIDA_DEMO_ENABLE_REALISTIC=1` | **是，图像模型** | 无缓存的 run 会调用图像模型；单进程有非阻塞锁/不自动重试，但直接公开仍可能被刷 |

**推荐上线初始配置：`-DisableRealistic -DisableLLM`。** 这仍然保留32件衣橱、推荐/轮换、配饰开关、风格分析、单品拼贴、A/B/C实时换装；只是风格意图由本地规则解析。如果正式站需要在线Qwen增强，请先确定由正式网站登录态/网关鉴权、仅登录用户可调、按IP/用户限流、并发/日预算与额度告警，然后再单独设 `YIDA_DEMO_ENABLE_LLM=1`。demo自身没有账号鉴权/计费系统，不应裸奔公开在互联网。

本轮适配/验证没有调用任何在线文本或图像模型。

## 4. 上线验收

```bash
curl -fsS https://正式域名/outfit-demo/api/demo/health
# 期望（安全模式）：ok=true, wardrobe=32, realisticEnabled=false, llmEnabled=false, publicBasePath="/outfit-demo/"

# 打开页面并选一份样例（将正式域名替换为实际域名）
# https://正式域名/outfit-demo/?run=20261220_164028_f9baf5
```

浏览器 Network 中应只出现 `/outfit-demo/...` 的请求，返回200/304；图片路径为 `/outfit-demo/assets/...`、`/outfit-demo/outputs/...`。若出现根路径 `/static/...`、`/outputs/...` 或404，通常是：
1. 没设 `YIDA_DEMO_BASE_PATH=/outfit-demo`；
2. 网关没转发全部资源路径；
3. `proxy_pass` 末尾漏了 `/`，前缀没有剥离。

仓库证据：[proxy-prefix-check.json](review/proxy-prefix-check.json)（HTTP）、[proxy-prefix-ui.json](review/proxy-prefix-ui.json)（真实浏览器）、[proxy-prefix-ui.png](review/proxy-prefix-ui.png)。本地用回环剥离代理验证了：
- 规范样例在新前缀下完整渲染，拼贴768×1024、换装显示“7个静态图层·实时合成”；
- 46次浏览器请求全部在 `/outfit-demo/` 前缀内，0个4xx/5xx、0个页面错误；
- 经挂载前缀通过UI新提交推荐成功，返回 `本地规则·风格精选`，审计无文本 response；
- `POST /outfit-demo/api/demo/realistic` 为503且没有调用图像 Provider；根路径 `/api/demo/health` 经正式前缀网关为404（不会意外绕过）；
- 不设前缀的本地根路径模式回归通过：界面、API和拼贴正常。
