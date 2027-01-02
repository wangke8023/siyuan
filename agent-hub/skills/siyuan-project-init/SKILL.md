---
name: siyuan-project-init
description: 一次性将一个明确指定的现有代码项目接入思源 Agent Hub，梳理并验证项目知识基线、来源指纹、旧文档替换和后续维护入口。首次接入、迁移已有项目或明确重建基线时使用；普通开发、检索、记忆维护或凭据使用走 siyuan-agent-hub，不重新初始化。
---

# 思源项目初始化（一次性）

**只初始化当前用户指定项目，不遍历其他项目、全盘或凭据库。** 与日常 `siyuan-agent-hub` Skill 分离；分配独立授权 profile，保留现有项目规则。准备可只读，发布基线、注册真实范围、配置 Agent/Git hook 需对应授权。

## 执行顺序

1. 明确项目绝对根目录和所属个人/公司范围；使用 [接入说明](references/enrollment.md) 配置或验证 owner profile。不得自动复制管理员 Token、解锁笔记本、迁移密钥或写两套库。已接入时使用已有同范围 profile。先查 `status`，可复用已有知识，不因 Agent 更换而重建。
2. 用 `inventory` 做轻量盘点：根目录、Git 状态、栈/关键清单、文档、模块、启动测试和配置入口候选。只返回路径/数量，不全量读取；忽略秘密、生成物及无关目录。逐步阅读实际源码，核对旧文档，未验证标记未知。
3. 按项目规模整理小批量源绑定基线（建议 3–8 篇，单次最多 12）。见 [基线](references/baseline.md)。在查阅和验证代码前 `capture` 记录依赖指纹，验证后再次 capture，只有一致的内容才能进入计划，防止初始化时已过时。
4. `prepare` 创建私有可复验计划，明确新增/修订、旧记录 ID、证据、适用范围，非代码经验需真实来源。确认无重复后按用户授权 `apply`；在写入前及每条写入时校验原指纹，变更停止。绝不覆盖或删除旧文档；确认新版本才替代。失败/不完整不得报告初始化成功。
5. `status` + 日常 Skill 的 `source-guard --working-tree` 回验；若计划要提交 Git，再 `source-guard --git-index`。只给后续 Agent 简洁的日常约定（见 [联动](references/baseline.md)），项目规则/hook 改动需要明确授权且保留原规则。之后使用日常 Skill 的 task-start/task-finish，初始化 Skill 不参与普通任务。

命令、输入格式和重试边界见 [基线](references/baseline.md)。本 Skill 不另造知识库存储或凭据服务；复用日常 Skill 的原生 API 和安全边界。
