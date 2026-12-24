# Changelog

## v0.2.0 - 2026-12-24

真实问题修复（不新增技能，仍为 6 个）：

- **service-backup**：备份顺序改为先生成新备份 → 完整性校验/可恢复验证 → 通过后才清理过期旧备份；校验失败保留全部旧备份。明确禁止把正在写入的 SQLite 原文件及 `-wal`/`-shm` 打进归档，必须用 `.backup` 一致性快照，示例脚本已按此重写。
- **disk-cleanup**：明确 Docker 交互式 prune 不是 dry-run（确认即真删），给出只读预检方法（`docker system df -v`、候选镜像/卷清单）；truncate 活跃容器日志降为最后手段并写明风险；说明日志轮转配置只对新建容器生效，已有容器需重建。
- **ssh-hardening**：纯密钥登录需同时关闭 `KbdInteractiveAuthentication`/`ChallengeResponseAuthentication` 并检查 `Match` 块覆盖；验证清单增加带条件生效值查询与新会话实测（密钥成功、密码与键盘交互均被拒）；全流程加入独立审批关卡与回滚步骤。
- **全部 6 个技能**：每个 SKILL.md 独立写明所需权限、适用系统、危险操作清单、审批步骤，不再只依赖 README 安全约定（Agent 可能只加载单个技能）。

新增：

- `scripts/validate.py`：标准库校验脚本，查 frontmatter 完整性、四节齐全、无真实 IP/邮箱/令牌特征，失败退出码非零。
- `.github/workflows/validate.yml`：push/PR 时自动运行校验与测试。
- `tests/run_tests.py`：隔离环境测试，在临时目录模拟备份-校验-清理顺序（断言校验失败时旧备份不被删）并自测校验脚本。
- `examples/inspection-report.example.md`：脱敏完整巡检报告示例（虚构数据）。

## v0.1.0 - 2026-12-24

First release: 6 homelab ops agent skills (docker-health-check, service-backup, disk-cleanup, ssh-hardening, nginx-reverse-proxy, renewal-tracker). Bilingual README.
