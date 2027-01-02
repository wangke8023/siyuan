# Agent Hub 客户端外观与交互

本次独立分发在现有编辑引擎和工作区协议基础上统一视觉，不重新实现编辑器、不改变文档、Agent 记忆或保险库数据格式。设计目标是接近 macOS 原生控件的克制、清晰、可读和一致体验。

## 六套内置主题

| 模式 | 名称 | 持久化标识 | 正文底色 | 强调色 |
| --- | --- | --- | --- | --- |
| 浅色 | 瓷白 Porcelain | daylight | #ffffff | #0064cc |
| 浅色 | 暖砂 Linen | hub-linen | #fffdf8 | #924a2b |
| 浅色 | 冰蓝 Glacier | hub-glacier | #fafdff | #126780 |
| 深色 | 石墨 Graphite | midnight | #191b1f | #75afff |
| 深色 | 深海 Nocturne | hub-nocturne | #111a29 | #89a6ff |
| 深色 | 松林 Forest | hub-forest | #14201d | #80d7b3 |

- 延续现有默认主题标识，升级时不重置已选浅色、深色或系统模式；两组主题各自记忆。四套扩展配色在 Agent Hub branded build 成为只读内置资源，同名用户主题不会覆盖它们，也不会被删除。
- 主题卡片展示真实的正文、导航与强调色，有键盘焦点/已选标记，使用同一个设置保存与内核回读流程；保存失败恢复已确认值，快速重复提交被拦截。第三方主题选择器与原配置保留。
- 标题栏、页签、文档工作台、停靠栏、设置侧栏、弹窗、菜单统一设计语言，保留既有拖放、窗口命中区、编辑器排版偏好和紧凑模式。支持减少动态效果。
- Agent Hub 从主菜单直接进入；外观模式菜单可直达主题设置。Agent Hub 面板显示知识检索、长期记忆、凭据治理及 VaultFill 汇总，窄屏自动单列。原生 macOS 保险库为独立安全窗口，使用系统浅/深色与原生材质、列表、表单和焦点行为，不接受渲染进程指定任意主题文件或命令。六套配色作用于思源主客户端；保险库仍遵循系统外观。

## 安全和性能

所有主题只有 CSS/静态 JSON，不包含脚本、网络资源或自定义字体下载。视觉卡片为简单 CSS 图形，不读取用户笔记。凭据面板仅显示已审查聚合计数；隔离 QA 不能读取真实保险库、创建配对码或打开真实 OwnerVault。原生个人认证、隐私遮蔽、生命周期、版本冲突检查及 30 秒剪贴板保护不改变。列表采用懒加载布局以缩小可见行渲染成本。没有增加模型调用、智能体请求或常驻后台任务。

## 验收入口

在独立 checkout 构建前端 app、desktop、mobile、export、markdown 与 Electron；构建带 `AgentHubDistribution=1` 的内核，并按 `package-local-macos.py` 生成独立签名候选。不得在已安装应用或真实工作区内测试。

- `app/src/config/tabs/themeGallery.test.ts`：六套实际主题及预览色值一致、文本和按钮对比度≥4.5、标记/转义、只读、并发、失败恢复、焦点保留与 320px 容器。
- `app/src/config/tabs/agentHubTab.dom.test.ts`：真实 Electron IPC 边界、原生管理入口、配对请求、错误不回显、浅色与窄屏深色。
- `kernel/util/appearance_path_test.go`、`kernel/model/appearance_packages_test.go`：内置路径、六主题发现/模式/版本、第三方主题保留、同名包不覆盖。
- `product/tests/ui-browser-e2e.py --checkout <独立源码> --kernel <branded kernel> --chrome <Chromium executable> --out <新验收目录>` （需要 Python Playwright）：实际桌面/移动入口，真实 Chromium 和独立内核，六主题逐一键盘选择、系统模式保留、实际编辑及重载、触控和窄屏；输出截图及日志。
- `product/tests/ui-macos-e2e.py --candidate <已签名独立.app> --out <新验收目录>` （需要 Python websocket-client）：真实签名候选隔离首启、直接进入 Agent Hub、拒真实凭据与配对、主题切换和冷启回读，不安装、不激活前台，CDP 仅绑定到专用临时回环端口。

实体验收应另行涵盖当前日常工作区升级、真实输入法与 VoiceOver 以及授权后的原生保险库使用；不能以合成测试冒充用户正式环境验证。
