# Inkshade for Codex

Codex 的 Inkshade 浅色与深色主题。界面色和语义色映射自[共享色彩 Token](../../tokens/tokens.json)，字体在两份 `.theme` 文件中设置。

## 导入

Codex 会分别保存浅色与深色主题，因此需要导入两次：

1. 打开 Codex → 设置 → 外观。
2. 在“浅色主题”中点击“导入”，粘贴 [`inkshade-light.theme`](inkshade-light.theme) 的完整单行内容。
3. 在“深色主题”中点击“导入”，粘贴 [`inkshade-dark.theme`](inkshade-dark.theme) 的完整单行内容。
4. 将外观模式设为“系统”，即可随系统自动切换。

两套主题均设置 `opaqueWindows: true`，减少桌面背景对侧边栏明暗的影响。UI 字体使用 `PingFang SC`，代码字体使用 `JetBrains Mono`，未安装代码字体时由 Codex 使用本机后备字体。

## Token 映射

| Codex 字段 | Light | Dark | Token 来源 |
|---|---|---|---|
| `accent` | `#b7791f` | `#e6bf7a` | `colors.*.primary` |
| `surface` | `#f5f3e9` | `#2d2e2d` | `colors.*.canvas` |
| `ink` | `#29271d` | `#e9e6dc` | `colors.*.ink` |
| `semanticColors.diffAdded` | `#4b6f3d` | `#9ab889` | `colors.*.success` |
| `semanticColors.diffRemoved` | `#7c1b13` | `#ea928a` | `colors.*.error` |
| `semanticColors.skill` | `#2c6f75` | `#75b5bc` | `colors.*.accent-teal` |

浅色与深色的 `contrast` 分别设为 `45` 和 `60`，避免客户端迁移旧设置时自动打开高对比度模式。代码高亮基于 Codex 内置 `Absolutely` 主题，界面色仍由 Inkshade 覆盖。

## 侧栏滚动条

滚动条由 Codex 绘制。浅色模式下若出现白色轨道和纯黑滑块，请检查「设置 → 外观 → 高对比度模式」。选「关」可恢复透明轨道，选「系统」则跟随系统的辅助功能设置。重新导入主题不会重置这个独立选项。

## 兼容性

主题文件使用 Codex 当前的 `codex-theme-v1:` 分享格式。若未来 Codex 更改导入协议，需要根据应用导出的最新主题字符串更新本目录。
