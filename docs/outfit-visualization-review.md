# 开发前审查记录（2026-12-12）

## 仓库与约定

用户提供最新仓库 `https://github.com/hanyu0510/Softwear_Enginering_Big_Project` 后执行 git fetch。原本地最新为e598964，远端最新ce0daf3；在干净工作区创建feature/outfit-visualization后fast-forward同步远端。未merge到本地main、未push、未重写历史。另一个wardrobe-outfits有大量未提交修改，原样保留。

框架为Python/FastAPI、SQLAlchemy/SQLite，以及Vue3/Vite/TDesign前端。正式前端本次没有编辑。共用工程入口backend/app/main.py、app/api.py，业务按account/wardrobe/community/recommendation模块组织；独立recommendation包提供既有推荐算法和LLM适配。

优先遵循仓库《衣搭_开发对齐文档.md》。docs/api-contract.md仍是早期讨论草稿；Big_Project根目录旧Word草案不覆盖已落实的统一契约。采用/api/v1、公用响应外层、真实登录身份及现有枚举；新增字段均可选，独立文档详列。

## 身份、衣物与图片

账号签发服务端会话的Bearer access token，刷新凭据走HttpOnly Cookie；公共CurrentUserId优先验证真实会话。开发环境原有dev:user token机制仍存在，未修改。新接口不接受userId参数，不因公开衣物而放开其他用户生成权。

Item主键为item_编号，图片通过image_file_id关联UploadedFile；字段含category、color/colors、warmth、material、pattern、season/style/occasion数组、visibility、source、verify_status和软删除时间。类别为tops/bottoms/outerwear/dress/shoes/bag/accessory/other；颜色用语义中文，风格等封闭枚举沿用原项目。

POST uploads/image支持JPEG/PNG/WEBP，最多10MB；原图和缩略图存本机用户目录，文件元数据入共用数据库。GET uploads/{fileId}按所属用户和已有公开/帖子授权鉴权。对外图片URL不是可以直接喂给云模型的公网地址。因此新服务直接查询本人UploadedFile后读取原始存储文件并编码为Data URL，不向模型发送localhost URL，也不暴露文件路径。

## 推荐与模型

现有POST recommendations、GET recommendations/{id}有持久推荐ID；items条目含source/id/name/imageUrl及属性，可由owned衣物ID查询原始图片。推荐默认只读confirmed，心愿引用另有来源授权；新可视化只接受owned。既有LLMProvider保留qwen3.8-flash、OpenAI兼容chat/completions和当前解析/精排逻辑。

本地.env有LLM_API_KEY，实际base URL为maas.qianwenaiapi.com/compatible-mode/v1，不能把它误认成官方DashScope Key。未发现环境中另有DASHSCOPE_API_KEY。经用户明确批准后，查证平台公开模型页面，以同平台原生地址调用qwen-image-2.1-pro；最小真实请求成功，结果和requestId见实验目录logs/api_probe.json。没有将第三方Key转发到官方域名，也未替换原推荐模型。

现有衣物识别是disabled，不能伪称执行AI识图。导入时调用现有上传/衣物业务接口，新增兼容可选verifyStatus=pending；根据本地来源索引映射类别，其余属性留空。六件实验候选由可视预览人工核实类别/可见颜色后，经PATCH和confirm接口确认，剩余衣物保持pending。

## 数据库和运行数据

公共数据库采用文件型SQLite，账号/社区部分使用sqlite3、衣柜用SQLAlchemy Session，共享同一DATABASE_URL；已有初始化脚本和按列补齐迁移，没有现成统一Alembic revision链。新建两个独立表，沿用Base.metadata.create_all；另提供增量SQL，不更改旧表字段含义。

用户原先账号位于别人提供的trycloudflare临时网址，本地多个已知测试库均无这两个账号；该临时域名检查时无法解析。用户随后明确要求先完成功能、不再等待前端连接。因此在Big_Project/outfit_visualization_test/runtime/建立独立本地测试账号与数据库，不声称原远端账号已被导入；不改旧衣柜、帖子或原始素材。

194张有效原始图片全部通过HTTP上传，来源索引覆盖40个商品及多视角/多颜色图片，不能把194张等同194种不同商品。未发现鞋、包、配饰素材，因此本轮每组是上装+下装；Qwen在三次推荐中均选中同一条牛仔裤，三组上装不同。没有为了某个展示方案变更输入衣物。

## 本轮复用与新增

复用CurrentUserId、get_db、公用响应、Item/UploadedFile、推荐OutfitStore与既有生成推荐路由、persist_image及私有图片读取。新增独立visualization模块、Prompt文本模板、单worker任务队列、持久幂等映射、原图合成与实验脚本。不会训练/部署模型，不引入微服务/Redis/消息队列，不触碰无关业务逻辑。

## 后续补充轮审查与验收

以上为首次Pro轮审查的历史记录。后续按用户补充切换默认Turbo，并完成自然语言、仅锁定、语言＋锁定三类真实推荐。新轮三次推荐只有两种实际衣物组合，非上文旧Pro轮的三组上装组合。必须有recommendationId，新增持久visualization_plan和版本/必选项快照；细节不确定不编造。真人C1/C2比较及单次授权Pro失败如实保留，默认C1未升级。完整新证据以outfit_visualization_test/turbo_experiment_manifest.json为准。

用户又要求默认头发后，新增内置带短发的独立像素基础角色及透明PNG，原底模和已有结果保留。发型素材来自内置imagegen，没有追加Qwen换装请求，也不冒称新底模已经通过图像集成验证。默认资产路径支持部署、环境变量覆盖及哈希缓存隔离。
