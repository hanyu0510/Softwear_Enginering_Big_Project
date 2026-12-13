# Turbo版本与全量素材交接验证

2026-12-13，本次推送前完成以下检查：

- 后端及推荐全量回归：293项通过，0失败、0错误、0跳过，约435.6秒。
- 导入专项：7项通过，含默认不调用付费识图、清单防越界、去重、风格枚举兼容及Windows本地报告写入恢复。其中5项与全量回归重叠，合计295个不同测试。
- 1189张商品图片全部通过文件哈希和Pillow格式校验，清单无遗漏、无额外图片。
- 独立本地库通过真实注册和登录接口创建测试账号，先放入1件原有衣物，再通过业务接口导入全部1189张：新增1189、跳过0、失败0，账号衣物由1变为1190。
- 再执行导入：新增0、跳过1189、失败0，衣物总数保持1190，原有衣物仍存在。
- 显式接受自动元数据后确认993条；196条未复核素材保留pending。加上原有衣物，验证账号为994 confirmed、196 pending。
- 上述导入验证的AI识图与图像模型调用均为0。使用独立测试库，不接触团队现有测试账号；测试同学仍必须按交接说明导入自己的账号。
- 代码、素材清单和交接文件已检查，未包含实际API Key、账号数据库、Token、Cookie、浏览器整页快照或本机.env。

完整结果摘要见[机器可读验证记录](assets/visualization-turbo/validation.json)。原始JUnit与运行数据库留在本机已忽略的outfit_visualization_test/validation目录，不上传。

本轮回归成功不代表生成质量通过：此前9张Turbo图仍有单品遗漏或错误展示，详见[12图对照](visualization-turbo-results.md)。FastAPI on_event、AnyIO和WebSocket相关弃用警告仍存在；此次未扩大范围改造生命周期或依赖。

复现测试，在backend/执行：

```powershell
.\.venv\Scripts\python.exe -m pytest tests recommendation/test_recommendation.py
.\.venv\Scripts\python.exe -m scripts.verify_garment_library
.\.venv\Scripts\python.exe -m scripts.verify_team_library_import
```

最后一条会在仓库内新建独立的全量导入测试库，禁用模型、创建随机测试凭据且不打印凭据。它不替代主要测试账号的全量导入；真实测试账号操作见[组员交接](turbo-visualization-team-handoff.md)。
