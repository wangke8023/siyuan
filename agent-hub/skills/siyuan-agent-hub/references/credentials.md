# 统一加密凭据库

正式迁移前读写继续遵循现有 agent-secrets；正式切换只由所有者在一次真实迁移、回读、原 SDK 兼容验证成功后执行。此 Skill 不迁移真实密钥，也不创建新 key/database，不会在失败时回退旧账号。支持 text、json、binary，最大 8 MiB。元数据查询、存入和原生 AES-GCM 历史版本由已存在的 Agent Hub vault 实现。

已切换后，由所有者直接在 0600 profile 文件的 vault 节点设置：
```json
{"authoritative":true,"runtime":"/absolute/path/to/agent_hub","state":"/absolute/owner/private/vault","namespaces":["example_personal"],"operations":{"status":"/absolute/private/status-ticket.json"}}
```
路径均由所有者核实；不要自行发现或打印真实状态目录。每个 profile 仅授予所需命名空间。VaultFill 的浏览器登录集合不属于 Agent 密钥入口；配对保持原生一次性授权。

使用示例（引用和非秘密文件路径）：
```sh
python3 scripts/hub.py --profile personal secret-describe secret://example_personal/service_key
python3 scripts/hub.py --profile personal secret-put secret://example_personal/service_key --clipboard
python3 scripts/hub.py --profile personal secret-put secret://example_personal/keyfile --file /absolute/private/input --kind binary --expect-version 2
python3 scripts/hub.py --profile personal secret-run status
```

正式使用推荐所有者预先批准具体操作，运行 `scripts/issue_grant.py` 在本机终端隐藏写入 ticket。凭据版本、授权对象、固定可执行文件 SHA256、参数、绑定方式、次数和时限锁定。支持一项操作多个密钥（例如 AK/SK）、文本环境变量、二进制/私钥临时文件、stdin JSON；每个绑定必须在当前 profile 命名空间、版本仍相同。CLI 返回退出状态，完全屏蔽标准输出和错误；独立健康检查应只返回白名单状态。此方式不支持任意解释器或脚本动态注入，临时文件在同步命令结束后清理；如需自行开发业务程序，所有者审核后固定其可执行文件，不能放宽 grant 以支持任意代码。凭据写入需显式指定秘密来源，不以模型输出或知识提炼自动生成密码。轮换时先 describe 并使用最新版本，冲突暂停。凭据变更会使旧授权失效。

Token、ticket、授权码、原始数据库、解密材料、剪贴板内容及模型日志均不应进入仓库或分发包。此机制保护常规访问、授权范围和路由，不是对任意同 OS 用户程序的强制隔离。

多凭据所有者授权示例（明确在本人终端执行，所有参数只是引用）：
```sh
python3 scripts/issue_grant.py project-a service-check /absolute/reviewed/bin/healthcheck   --env CLOUD_AK=secret://example_personal/cloud_access_id   --env CLOUD_SK=secret://example_personal/cloud_secret   --file-env TLS_KEY_FILE=secret://example_personal/tls_private_key   --stdin-json API_TOKEN=secret://example_personal/service_key --minutes 10 --uses 2
```
该命令先展示无密钥明文的操作范围，再经本机明确确认生成一次性票据。所有者将文件路径登记在 profile.vault.operations；不得输出或复制票据本身。为兼容已颁发的原生单项 v1 ticket，CLI 也支持现有 ticket。

### 用途与分类

`--kind text/json/binary` 仍只是存储格式。若当前任务已明确凭据用途，可用 `secret-put ... --purpose api-key` 创建时原子标记；更新已有分类需加 `--expect-classification-revision N`。不根据旧密钥名称或明文猜测，旧记录默认未分类。用途支持 unclassified、password、api-key、access-token、cloud-credential、ssh-key、tls-key、signing-key、encryption-key、database-credential、service-account、session-cookie、other。

`secret-classification secret://项目/键` 查询引用的元数据；`secret-classify ... --purpose password --expect-revision N` 仅修改分类，不改凭据值/版本。若指定 `--category cat-...`，ID 必须由所有者事先登记在 profile 的 `vault.category_ids` 中；不要读取整个保险库分类目录，也不要自行扩展命名空间。分类不是授权机制，类别名称不进入模型上下文。原生所有者窗口负责创建/重命名分类和管理 VaultFill 独立集合。
