# 三种展示类型的真实Turbo结果

2026-12-13：三份真实Qwen推荐，每套7件相同输入，在像素角色、AI拼贴、原图程序拼贴、真人C1之间做对照。图像模型为`qwen-image-2.1-turbo`，9次实际调用；3张原图拼贴不调用图像模型。

![12张实际对照图](assets/visualization-turbo/overview.jpg)

原始轮次使用1035条候选；本次交接库进一步包含旧商品的全部194张视角图，因此总数为1189。轮次结果保留，不冒称曾用新增视角重新生成。

| 搭配 | 像素角色 | AI拼贴 | 原图程序拼贴 | 真人C1 |
|---|---|---|---|---|
| 粉色千禧街头 | [查看](assets/visualization-turbo/pink_y2k_pixel_avatar.png)：遗漏开衫、包、帽子和手链 | [查看](assets/visualization-turbo/pink_y2k_collage_ai.png)：误生成人物、包型改变 | [查看](assets/visualization-turbo/pink_y2k_collage_composition.png)：7件原图完整，排版偏小 | [查看](assets/visualization-turbo/pink_y2k_realistic_model.png)：遗漏开衫、鞋包和手链 |
| 清爽学院日常 | [查看](assets/visualization-turbo/rl_preppy_pixel_avatar.png)：遗漏外套和包，鞋款改绘 | [查看](assets/visualization-turbo/rl_preppy_collage_ai.png)：无头穿着体，缺鞋包配饰 | [查看](assets/visualization-turbo/rl_preppy_collage_composition.png)：补前景蒙版后完整，腕表低清 | [查看](assets/visualization-turbo/rl_preppy_realistic_model.png)：遗漏外套和配饰，鞋被替换 |
| 暗黑银饰街头 | [查看](assets/visualization-turbo/gothic_rock_pixel_avatar.png)：遗漏开衫、包、项链 | [查看](assets/visualization-turbo/gothic_rock_collage_ai.png)：非独立拼贴，多件遗漏 | [查看](assets/visualization-turbo/gothic_rock_collage_composition.png)：7件原图完整，布局待优化 | [查看](assets/visualization-turbo/gothic_rock_realistic_model.png)：遗漏外套、鞋包与首饰 |

9张AI图均有严重视觉失败；接口调用成功不等于视觉验收通过。像素角色保留默认短发，但风格偏平滑数字插画，原生像素轮廓不足。混合方案侧卡使用原图，不能以侧卡完整掩盖中央人物未穿齐。

三套实际推荐都选择了同一条黑裤，粉色与暗黑两套还选择相同开衫和鞋，未人为替换。真人C1仅固定文字设定，不保证脸完全一致。学院大衣原裁图含附带耳饰，原图合成通过蒙版排除；两侧参考卡仍可能显示原始裁图缺陷。交接库将这张图标记为待前景复核。

[选中原图](assets/visualization-turbo/selected_inputs.jpg) · [实测耗时、调用ID与逐图评价](assets/visualization-turbo/results.json) · [测试账号全量导入说明](turbo-visualization-team-handoff.md)

现阶段原图程序合成保真较稳定，布局仍需调整；像素和真人方案继续保留供后续调试。未因本轮视觉失败自动升级Pro或追加付费重试，实际计费以供应商账单为准。
