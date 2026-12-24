# Changelog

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
