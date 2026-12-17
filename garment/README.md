# 全量测试商品图片

本目录随仓库提供 **1,189 张真实参考图片**（约98.4 MB），无需重新爬取。图片、统一清单 `images.csv`、分类元数据 `images.json` 和哈希摘要 `summary.json` 一起提交。

| 来源 | 张数 | 口径 |
|---|---:|---|
| `xiaohongshu/` | 995 | 穿搭拼贴中提取、去重后的单品裁图，含鞋133、包125、配饰358 |
| `brandy/` | 194 | 40件商品的多视角或多颜色展示图 |
| 总计 | **1,189** | 图片参考数，不等于独立款式数 |

每张图均有相对路径、分类、来源链接、素材ID和SHA256。原始轮播拼贴、浏览器整页快照、Cookies、账号数据库和密钥没有打包进来。

**测试同学必须把全部1,189张图片导入主要测试账号，不能只挑几张样例。** 完整操作见 [测试交接说明](../docs/turbo-visualization-team-handoff.md)。使用清单导入，不要递归扫描整个项目；生成示意图不是衣物原图。

导入默认不调用AI识图，保留分类、颜色和风格，并设为待确认。993张标记为`auto_checked`，表示通过自动检查而非逐件人工验收；另外2张已有前景混入问题（catalog_index 28、380），以及194张旧商品图保持待确认。确认可用衣物后再做推荐；可以在抽查并接受自动元数据后显式使用`--confirm-auto-checked`确认993条，不能把其余196条强行当作干净前景。

在`backend/`执行：

```powershell
.\.venv\Scripts\python.exe -m scripts.verify_garment_library
.\.venv\Scripts\python.exe -m scripts.import_team_test_wardrobe --email test@test.com
```

脚本提示输入密码；不要把密码或Token写进Git。导入走登录、上传、衣物业务接口，保留已有衣柜和帖子，支持哈希去重与失败报告。报告位于仓库的`outfit_visualization_test/team_test_account_import.json`，该目录不提交。

图片来源和可见品牌仅用于本课程测试，不构成商品真伪、型号或销售声明。来源图中的商标、文字、低清与残留背景不保证已移除。
