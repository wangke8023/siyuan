# 接入通用 Agent Hub

Skill 文件本身不携带登录信息，也不会自动开放思源。Agent 必须在所有者授权的本机账户/受控执行器中运行，有 Python 3.10+。macOS 已安装 Agent Hub 时用其独立工作空间，不连接原版思源。

1. 在独立思源内为每个范围创建两个专用、**非加密且允许 Agent 处理**的笔记本，例如“项目A · 知识”和“项目A · 待确认记忆”，取笔记本 ID。不要使用私人加密笔记、公司共享数据或整个工作空间作为默认范围。
2. 在思源设置中取得本机 API Token，由所有者以隐藏输入方式执行 `python3 ../siyuan-agent-hub/scripts/enroll.py`，配置固定回环地址/端口、范围、笔记本 ID；代码项目额外填写受授权的本地源码根目录。配置只保存在本机 0700 目录、0600 文件，永不随 skill 分发。配置前确保回环内核启动，Token 已由主人设置且该实例是独立工作空间。不要通过 Agent 聊天粘贴 Token。
3. 运行 `python3 ../siyuan-agent-hub/scripts/hub.py --profile <name> doctor`。只有已配置并在线的 profile 才能使用。固定端口变更时由所有者更新连接（不要扫描端口）。macOS 独立版支持所有者在 profile 中显式配置独立 KernelHome 的 port.json、受信的 SiYuan-Kernel 可执行路径及 workspace_dir，自动匹配真实监听进程和精确工作空间；不扫描网络、端口或其他 profile。在新设备/远程执行器，从该设备进行显式连接配置；**不能仅通过安装 Skill 获得其他设备/工作空间的授权**。不支持本机工具或无法连接时必须报告不可用。
4. 每个 Agent 把完整的 `siyuan-agent-hub/` 目录放入其支持的 Agent Skills 目录。Codex 常用 `~/.codex/skills/`；Claude Code 常用 `~/.claude/skills/`；OpenClaw、Pipeline 使用各自的 Skills 安装入口。如果运行时仅在显式调用时加载技能，把 `$siyuan-agent-hub` 设置为该 Agent 工作流的启动/任务完成步骤。安装并不能强制所有 Agent 每轮触发；不要谎称无须运行时支持。独立 profile 可以共用同一授权笔记本，但必须各自明确获得许可。
5. 确认原 agent-secrets 的正式入口已经切换并且迁移/回读成功后，由所有者设置凭据 profile（见 credentials.md）。之前不在新旧库双写。

本桥接是所有者授权的本机 CLI，不是远程 MCP 服务。使用原生 SiYuan 管理 API 仅在一个固定授权 profile 内执行窄化命令；从不公开管理员 Token 或通用 HTTP 代理。原生 Memory MCP 的 AgentOnly guard 未减弱。读取长期记忆仅支持当前 scope 的直接用户确认记录；其他来源的记忆不经此适配器导出，仍由思源原生的来源校验路径处理。开启 `native_memory_enabled` 前所有者应确认思源已启用该记忆能力，且该 profile 范围允许模型读取。原生确认写操作可能触发已配置记忆模型的概览生成，需由所有者明确启用 `allow_confirmed_memory_writes` 并接受该数据/成本边界，未启用时只存待确认候选。

配置文件 owner-only 是普通本机同 OS 用户信任边界，不是对恶意本机程序的隔离。不要将 profile、token、grant 或整个用户目录挂载到不信任的容器。远程服务需要另行设计认证、TLS、每 Agent 独立权限；不使用 ssh port-forward 绕过授权。

可选 macOS 重启后自动发现（所有者手动配置，路径以真实独立应用为准）：
```json
{"port_file":"/absolute/independent/KernelHome/.config/siyuan/port.json","trusted_kernel":"/Applications/SiYuan Agent Hub.app/Contents/Resources/kernel/SiYuan-Kernel","workspace_dir":"/absolute/approved/workspace"}
```
只读取所有者指定的非组写入/非世界写入 port.json，核验登记 PID 的实际可执行文件和监听端口，然后通过已授权 API 验证精确 workspace_dir。固定连接也建议钉住 workspace_dir。若没有唯一匹配，则拒绝操作，不猜测目标。Linux 等主机使用已授权固定回环端点。

补充验收方式：在独立合成工作空间运行 日常 Skill 的 `tests/e2e.py --codex-runtime` 会启动新的 Codex CLI 会话和临时 CODEX_HOME，经本机确定性模型替身验证 Skill 被发现、实际工具调用、不同会话接续及过时正文拦截；它不测试真实模型的自主选择，也不自动配置其它 Agent 宿主。
