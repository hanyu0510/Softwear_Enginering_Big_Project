# 默认像素角色 v1

2026-12-13 更新：三套穿搭已用此固定短发角色实际调用 Turbo，短发与基本形象保留，但衣物和配饰仍有遗漏，风格偏平滑插画。结果见仓库 `docs/visualization-turbo-results.md`。下方12月12日的“未验证”描述是素材制作当时的历史记录。

`pixel_avatar_default.png` 是带深色偏分齐下巴短发的独立成年像素角色，透明背景，基础背心及短裤仅为初始化底装，不是推荐单品。由内置 imagegen 工具基于独立 Everskies 设计基础角色制作；不是来自衣物商品模特，也不是 Qwen 实验结果。原基础资源出处：https://everskies.com/community/forums/creativity/may-2024-design-rules-44891233 。这是衍生测试素材，不冒称官方原版；正式发布前团队可换为自有角色。

2026-12-12 根据用户要求增加默认头发。保留原脸/比例/站姿为目标，生成式编辑不能保证像素级不变。初次无衣底模编辑被工具输出安全检查拦截，采用有不透明基础内搭的安全版本后成功。未增加 Qwen 图像调用；没有新付费换装验证，不更改既有实验结果。

Settings 默认与空 PIXEL_AVATAR_BASE_PATH 使用本文件；非空自定义路径和本人 avatarReferenceFileId 仍可覆盖。文件SHA256与Prompt内容版本参与任务缓存，旧任务保留原参考指纹。初始化底装必须被所选服装替换。

生成方式：内置 imagegen（非 CLI）。最终 Prompt：

```text
Use case: precise-object-edit. Edit the provided pixel-art wardrobe initialization character into a modestly clothed ADULT game avatar with a default hairstyle. Keep the original adult facial identity, natural body proportions, front-facing standing pose, skin tone and crisp pixel-art style as closely as possible. Add a neat dark charcoal-black chin-length straight bob with a subtle side part, complete scalp coverage, slim side locks framing the cheeks, and understated pixel highlights. Keep shoulders and future garment outlines unobscured. For a safe wardrobe initialization resource, dress the character in a plain opaque light-gray high-neck sleeveless athletic top and plain opaque light-gray fitted mid-thigh shorts. Fully cover the torso, chest, pelvis and upper thighs. No nudity, no see-through fabrics, no sexualization. One adult character only, head and feet fully visible, natural relaxed arms, no shoes, accessories or text. Transparent background with comfortable margins. This is a neutral adult dress-up game base sprite, not an outfit experiment result. Preserve transparency.
```
