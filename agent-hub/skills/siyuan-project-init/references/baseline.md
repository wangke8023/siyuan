# 初始化既有项目：知识基线与执行闭环

## 基线取舍

以真实源码为准，不机械规定固定篇数。通常：
- **项目定位与边界**：服务对象、核心职责、技术栈、实际运行/外部依赖、关键不变量。
- **架构与入口**：模块关系、真实调用链/数据流、协议/存储及主要入口，明确依赖文件和版本。全局结构用 tree_guard；大项目按子系统拆分，不全量抄代码。
- **研发与交付**：确实存在的启动、构建、测试、发布、回滚入口；区分已运行验证和未运行。未获授权不在生产执行。
- **实现决策与避坑**：能回溯到实际源码/版本/验证的决策，哪些曾失败、适用和失效条件。旧文档不能代替证据。
- **交接与开放问题**：当前状态、已确认边界、实际待办、未验证项。涉及源码的事实也要绑定源码；非代码经验保留原始依据。

优先给每篇简短摘要+细节引用，避免维护复制版全套 README。旧资料如果无法核实，应保留旧记录未确认状态，不作为已验证项目事实。现有凭据只在已授权密钥库按引用存取；不读取配置文件里的秘密，不导入聊天/原始日志。

## 命令

用本 Skill 的绝对路径调用 `scripts/bootstrap.py`。默认候选位置为同级日常 Skill，其他安装结构用 `--runtime-dir <绝对路径>` 明确选择受信源码。所有命令 JSON 输出；计划文件必须位于本地私有目录，禁止加入 Git。

```sh
python3 scripts/bootstrap.py --root /project inventory
python3 scripts/bootstrap.py --root /project --profile project-a status
printf '%s' '{"source_dependencies":["src/main.ts","package.json"],"tree_guard":true}' | python3 scripts/bootstrap.py --root /project --profile project-a capture
```

capture 返回 source_digest。读取和验证前后应取得相同摘要：不以捕获成功代替实际阅读/测试。若摘要不同，重新检查；不得把过时内容刷成新指纹。非代码记录提供明确 source_noncode_reason，不冒充源码绑定。

prepare 的 stdin 格式：每条记录使用 runtime knowledge-save 字段，operation_id 可由工具生成；`expected_source_digest` 必须来自上面的 capture。既有知识库非空时，先逐项检查相关标题/ID，`reviewed_existing:true` 才能准备计划；每个新记录写 `existing_review_reason`（如没有同主题已验证记录），或者明确 `supersedes` 旧 ID。不得创建重复架构文档。

```json
{"reviewed_existing":false,"knowledge":[{"title":"实际模块与路由","category":"project","content":"依据当前源码核实的结构事实","source":"repo:src/main.ts, package.json","verification":"实际阅读入口文件；测试结果与限制","applicability":"当前源代码版本；入口或依赖变化时失效","source_dependencies":["src/main.ts","package.json"],"tree_guard":true,"expected_source_digest":"capture 返回的64位摘要"}]}
```

```sh
python3 scripts/bootstrap.py --root /project --profile project-a prepare --plan /absolute/private/project-baseline.json < reviewed.json
python3 scripts/bootstrap.py --root /project --profile project-a apply --plan /absolute/private/project-baseline.json --confirm
python3 scripts/bootstrap.py --root /project --profile project-a status
```

prepare 只生成新 0600 计划，拒绝覆盖，记录实际目标题目、源指纹与当前笔记 ID，不写思源。apply 只在已明确授权的项目范围，计划/范围/指纹/当前知识集合均通过才写入；每项回执和维护检查决定是否 complete。部分失败用同一计划/operation_id 回验续写，禁止换 ID 重复创建。来源或知识集合新变化时，先审查再生成新计划。初始化不自动创建 notebook 或真实授权 profile，不向同项目之外存内容。

## 日常联动

初始化完成，日常只需要 `siyuan-agent-hub`；一次性项目 Skill 不加载。可供项目负责人加入既有 AGENTS.md / Agent 宿主任务流程的最短规则：

> 已接入 SiYuan Agent Hub（profile: 实际授权名）。有连续价值的任务先 task-start；源码修改后 task-finish 复核和更新对应知识；提交前 source-guard --git-index。过时知识不作为依据；密钥只用引用。

仅在用户授权配置项目规则时写入，保留原 AGENTS.md，不覆盖 hook。Git 门禁是可执行防线，不等于所有 Agent 已自动配置；尚未配的宿主需其负责人添加启动、任务结束及提交检查调用。项目初始化完成后新 Agent 应直接检索，无需重新初始化。
