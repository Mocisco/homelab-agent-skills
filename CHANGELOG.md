# Changelog

## Unreleased

变更：

- **全部 8 个技能**：SKILL.md 补齐 Risk / Approval / Rollback 三节（贴合各技能真实危险操作）；validate.py 新增对这三节的强制检查，CI 缺节即失败。

- **升级提醒**：使用新版 service-backup 示例前，请为定时任务设置 `EXPECTED_TABLE` 为实际业务表名。缺少配置、源库缺失或为空、快照缺少指定表时停止执行，保留旧备份。

- **docker-service-deploy**：新增单台 VPS 的 Compose 部署流程和示例，包含部署前检查、审批、启动、上线验证、更新及回滚。
- **tests/run_tests.py**：提取部署示例，用 Docker CLI 的 Compose 插件离线解析配置。
- **cert-expiry-check**：新增 nginx 引用文件、certbot 管理证书和指定域名端口的只读检查，报告到期时间、剩余天数、颁发者和域名匹配情况，列明续期、配置修改和重载的审批及回滚步骤。
- **README**：更新中英文技能列表与测试范围。
- **tests/run_tests.py**：登记 OpenSSL 依赖，提取证书检查函数进行离线测试。

验证范围：

- 静态检查：执行 `docker compose config`，验证缺少口令时报错及临时 `.env` 插值，检查固定版本、回环端口、挂载、重启策略、资源上限和日志轮转。未拉取镜像或启动容器，未实测 VPS 部署、反代访问、更新和回滚。
- 实际执行通过：`scripts/validate.py`、`tests/run_tests.py`。在临时目录生成自签证书，执行技能中的 Bash 函数，检查剩余整天、颁发者、域名匹配与不匹配、无效 PEM。
- 模拟通过：替换当前时间，覆盖到期前后及 1、7、30 天分级边界；原有 Python 备份流程为模拟。
- 未覆盖：真实 nginx 配置、certbot 清单、在线 TLS 握手及变更和回滚操作。

## v0.2.2 - 2026-12-24

变更：

- **service-backup**：过期清理由宽松的 `db-*.sqlite3` / `data-*.tar.gz` 匹配改为严格匹配时间戳文件名 `db-YYYYMMDD-HHMMSS.sqlite3` / `data-YYYYMMDD-HHMMSS.tar.gz`（GNU find `-regextype posix-extended` 正则），`db-manual.sqlite3`、`data-manual.tar.gz` 等手动备份不再被误删。
- **tests/run_tests.py**：新增手动命名与非时间戳命名的回归用例（Bash 实际执行与 Python 模拟各一份），断言清理后仍保留、受管时间戳过期文件仍被清；删除原有 SKIP 逻辑，外部依赖（bash、sqlite3、tar、gzip、sed、find、date、mktemp）缺失时直接失败并列明缺什么，退出码非零。
- **.github/workflows/validate.yml**：新增安装测试依赖并逐项确认命令存在的步骤，依赖不齐 CI 直接失败。
- **README**：中英文测试描述更新，写明测试包含实际执行 Bash 示例的隔离测试（损坏/空快照/归档失败时旧备份保留），不只是 Python 模拟。

验证范围：

- 实际执行通过：`scripts/validate.py`；`tests/run_tests.py` 全部用例，包括 Bash 示例在临时目录真实运行与新增的手动备份回归断言；依赖缺失路径以受限 PATH 实际运行确认退出码非零。
- 模拟通过：Python 版备份流程为顺序模拟。
- 未覆盖：真实服务器集成测试；CI 结果以 GitHub Actions 实际运行为准（workflow 文件推送需经浏览器，见仓库 Actions）。

## v0.2.1 - 2026-12-24

变更：

- **service-backup**：示例脚本的空文件校验由 `test -s A && test -s B` 改为逐项 `if` 判断（原写法在 `set -e` 下左侧失败不退出，校验会被跳过）；过期清理限定为备份目录顶层、命名符合 `db-<时间戳>.sqlite3` / `data-<时间戳>.tar.gz` 约定且超出保留期的文件，不再扫描整个备份目录；脚本参数改为可用环境变量覆盖（`BACKUP_DIR`、`DATA_DIR`、`RETENTION_DAYS`）。
- **ssh-hardening**：备份与回滚覆盖本次实际修改的全部配置文件，包括 `sshd_config.d/` 下的文件（备份名不以 `.conf` 结尾，避免被 Include 误加载）；新增改前确认救援入口（云控制台/VNC/带外访问）实际可用的步骤；新会话验证改为独立连接并禁用连接复用（`-o ControlMaster=no -o ControlPath=none`），密钥认证用 verbose 输出的 `Authentication succeeded (publickey)` 确认。
- **全部 6 个技能**：所需权限、适用系统、危险操作、审批步骤合并为紧凑列表，内容不删减，每个技能仍独立完整；删除重复叙述。
- **tests/run_tests.py**：新增 Bash 示例实际执行测试——从 service-backup 的 SKILL.md 提取脚本，在临时目录真实运行，覆盖正常、损坏快照、空快照、归档失败四种情况，断言失败时旧备份保留、清理只删命名符合约定的过期备份、无关文件不被删除。
- **examples/run-record.template.md**：新增脱敏运行记录模板（日期、技能、目标环境类型、执行步骤、结果、验证方式、脱敏说明），明确禁止放入服务器身份、密钥和原始日志。

验证范围：

- 实际执行通过：`scripts/validate.py`；`tests/run_tests.py` 全部用例，其中 Bash 示例四种情况为在临时目录真实运行技能脚本（故障用 PATH 垫片注入），校验脚本自测为实际运行。
- 模拟通过：`tests/run_tests.py` 中 Python 版备份流程为顺序模拟，不执行技能的 Bash 示例。
- 未覆盖：真实服务器集成测试（Docker 巡检、SSH 加固、nginx 反代、磁盘清理均未在真实主机上按本版技能执行验证）；CI 结果以 GitHub Actions 实际运行为准。

## v0.2.0 - 2026-12-24

- **service-backup**：备份顺序改为先生成新备份 → 完整性校验/可恢复验证 → 通过后才清理过期旧备份；校验失败保留全部旧备份。禁止把正在写入的 SQLite 原文件及 `-wal`/`-shm` 打进归档，必须用 `.backup` 一致性快照，示例脚本已按此重写。
- **disk-cleanup**：明确 Docker 交互式 prune 不是 dry-run（确认即真删），给出只读预检方法（`docker system df -v`、候选镜像/卷清单）；truncate 活跃容器日志降为最后手段并写明风险；说明日志轮转配置只对新建容器生效，已有容器需重建。
- **ssh-hardening**：纯密钥登录需同时关闭 `KbdInteractiveAuthentication`/`ChallengeResponseAuthentication` 并检查 `Match` 块覆盖；验证清单增加带条件生效值查询与新会话实测（密钥成功、密码与键盘交互均被拒）；全流程加入独立审批关卡与回滚步骤。
- **全部 6 个技能**：每个 SKILL.md 独立写明所需权限、适用系统、危险操作清单、审批步骤，不只依赖 README 安全约定。
- 新增 `scripts/validate.py`（frontmatter、四节齐全、无真实 IP/邮箱/令牌特征校验）、`.github/workflows/validate.yml`（push/PR 自动运行校验与测试）、`tests/run_tests.py`（临时目录模拟备份顺序并自测校验脚本）、`examples/inspection-report.example.md`（虚构数据巡检报告示例）。

验证范围：校验脚本与隔离测试在本地实际运行通过；备份流程为 Python 模拟，未执行技能的 Bash 示例；无真实服务器集成测试。

## v0.1.0 - 2026-12-24

First release: 6 homelab ops agent skills (docker-health-check, service-backup, disk-cleanup, ssh-hardening, nginx-reverse-proxy, renewal-tracker). Bilingual README.
