# Agent Hub 桌面接入

本页说明思源原生界面与独立 Agent 凭据服务的集成边界。基线 `siyuan-note/siyuan` 的 `44355b20959fb68dae34639cb940563c0486c399` 已包含原生全文/语义检索、长期记忆与 MCP 运行时，Agent Hub 保留这些能力，正文和记忆不会存放 Agent 凭据。

## 桌面入口

在本地 macOS 思源的设置中打开 **Agent Hub**：

- 搜索卡片反映原生语义检索配置，并进入原有搜索设置。
- 长期记忆卡片使用思源的原生记忆可管理性判断，进入原有管理界面或 AI 设置，不自动开启记忆模型、发起推理或绕过原有授权。
- 密钥卡片展示独立保险库的凭据/版本总数。读取失败显示不可用，未知计数为 `—` 而不是零。这里没有密码输入框、密钥详情或明文显示。
- VaultFill 卡片展示配对、集合、记录汇总数。配对数量不等于实时在线或已经成功同步。展开配对区后，选择新建独立集合或复用唯一现有集合，由系统原生确认对话框授权写入一次性配对码；随后在 VaultFill 的配对字段中粘贴。多个集合时禁止自动复用与合并。

Agent Hub 在 Web、移动端和远端内核客户端不显示。macOS 本机 Python 和独立保险库尚不可用时，不应把空状态解释为数据丢失或新库。

## 信任边界

- `app/electron/ipc/agentHub.ts` 通过现有 `siyuan-get` 分派注册两个专用指令，`{cmd: "agentHubStatus"}` 与 `{cmd: "agentHubPairCode", reuse: boolean}`。只允许已登记本地回环内核目标、匹配页面 origin 与路径、顶层框架，以及已初始化的普通窗口或经主进程批准的原生设置窗口。远端、非法字段、其他路径、未知窗口与子框架拒绝。
- 固定 `/opt/homebrew/bin/python3.11 -E -s -B`，使用打包内的 `agent-hub/secure-vault/agent_hub/hubctl.py`。开发构建从源码根目录解析此路径；生产包从 `process.resourcesPath` 解析。固定子命令为 `status`、`browser-pair-code --clipboard` 和 `browser-pair-code --reuse-single-collection --clipboard`，不允许渲染层提供任意参数或路径。子进程无 shell、固定环境、有限时限和输出上限；错误/异常仅返回统一失败状态。
- `status` 子进程返回精确聚合字段，主进程和渲染层分别白名单校验。任意额外字段、异常数值与不一致版本数均拒绝；只显示汇总数。状态请求合并同一时刻的读取，等待期间页面导航则不返回给不同来源。
- 配对请求具有排他锁；创建或复用前重新读取状态，复用必须恰好存在一个集合。只有用户在系统原生确认对话框选择复制后，才运行 clipboard-only 子命令；中途窗口导航则拒绝继续。命令结果重新校验且仅返回 `{ok, expiresInSeconds}`，不向渲染层返回集合 ID、原始配对码或错误内容。浏览器配对仍由用户在 VaultFill 解锁并粘贴，后续同步须单独验收。
- 此接入未改变思源已有的 Node/electron 渲染进程信任模型，因此不能将任意第三方插件或嵌入 JS 视为可信。不要在运行真实凭据库的桌面环境中安装不可信插件。凭据明文与密钥不得进入普通思源文档、MCP 搜索、网页 API、聊天、日志或 Git。
- macOS 两种打包配置显式包含 `agent_hub/**/*.py` 源码，排除 Python 缓存；实际数据目录在用户私有应用目录，不在仓库和发行包。正式独立发行需核对应用标识、签名、依赖、原应用数据隔离及回滚，不从上游自动更新覆盖当前定制版。

## 可复现验收

在隔离工作树中，以 Node 24、仓库锁定的 pnpm 和实际 Electron 运行时执行：

```sh
cd app
pnpm install --frozen-lockfile
pnpm run test:focused electron/ipc/agentHub.test.ts src/config/tabs/agentHubTab.test.ts src/config/tabs/agentHubTab.dom.test.ts electron/architecture.test.ts
pnpm run lint
pnpm run build:electron
pnpm run build:app
```

真实 Electron 隐藏窗口测试使用一次性本机回环服务器、独立用户数据/会话目录、合成状态与假确认/配对执行器；校验实际 IPC、配对选择和失效回退、接入边界、原生知识/记忆快捷入口、明暗主题、900px/440px 布局与状态徽章文本对比。可选 `SIYUAN_AGENT_HUB_QA_OUTPUT` 保存合成截图。测试绝不调用真实保险库或修改实际剪贴板，也不登录或接触真实浏览器密码数据。

本阶段构建与上述隔离 Electron 验收不等于完整原生思源内核/桌面安装包已签名发布，也不等于已经建立真实 VaultFill 配对或完成双向同步。正式安装和实际浏览器解锁/配对是后续独立验收点。

## 独立 macOS 本机发行候选

独立桌面产品名为 `SiYuan Agent Hub`，bundle ID 为 `org.siyuan.agenthub.desktop`。默认笔记内核 home 和 Electron 单实例数据均保存在 `~/Library/Application Support/SiYuan-AgentHub/`，首次启动和后续显式工作空间选择互相隔离；不读取上游工作空间环境变量，不注册上游 `siyuan://` 操作系统协议。使用 `-ldflags='-s -w -X github.com/siyuan-note/siyuan/kernel/util.AgentHubDistribution=1'` 编译独立 arm64 内核，阻止上游自动升级及接管旧应用。独立发行包只能通过经用户验收的专用升级包替换。真实保险库不进入 `.app`。

本机候选由 `package-local-macos.py` 从已经完成全部前端构建、官方 OCR 资源校验的隔离 checkout、标记过的内核和已签名的原生 OwnerVault helper 组装。脚本携带固定依赖、许可证、内置资源及 pandoc，拒绝路径逃逸、缺少构建或未校验资源，不覆盖现有应用或安装目录。macOS ad-hoc 签名仅用于本机候选完整性核验，不等同 Developer ID、公证或对其他人的可信分发；Quick Look 文件关联不在本机独立发行候选中注册，以免争用上游文件处理器。

完整候选的隔离验收由本机启动参数 `--agent-hub-isolated-root=<private-system-temp-directory>` 显式开启，仅接受系统临时目录中当前用户独占的 `siyuan-agenthub-qa-` 目录；该模式禁止调用真实保险库、配对码和原生 OwnerVault 启动 IPC，使用单独的内核 home 与 Electron profile。正常候选的凭据入口只从签名父包内固定 helper 路径启动，先校验父 bundle 与 helper 的完整性及各自 identifier，再由用户确认并验证本机身份，绝不使用渲染层传入的路径或任意命令。
