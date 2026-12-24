# homelab-agent-skills

自托管运维 Agent Skills 技能包：把真实自托管运维经验写成 AI 智能体能直接照着执行的操作手册。

A pack of Agent Skills for self-hosted homelab operations: real-world runbooks your AI agent can follow step by step.

---

## 这是什么

越来越多的人用 AI 智能体（Claude Code、Codex、Cursor、Hermes 等）帮忙管自己的服务器。但智能体缺的不是命令知识，而是**运维纪律**：改配置前先备份、关密码登录前先验证密钥、清理磁盘前先列清单确认、备份完要验证能恢复。

这个技能包把这些纪律和具体步骤写成一组 `SKILL.md` 文件。装上之后，你对智能体说"检查一下容器状态"或"SSH 被爆破了帮我加固"，它会按手册走：先检查、报告证据、破坏性操作等你确认、做完验证再汇报。

## 技能列表

| 技能 | 用途 | 典型触发说法 |
|---|---|---|
| [docker-health-check](skills/docker-health-check/SKILL.md) | 容器健康巡检：状态、重启次数、资源、日志异常 | "服务还正常吗" |
| [service-backup](skills/service-backup/SKILL.md) | 关键服务自动备份：密码库、数据卷、保留策略、恢复验证 | "给密码库做备份" |
| [disk-cleanup](skills/disk-cleanup/SKILL.md) | 磁盘空间治理：Docker 镜像/日志/journal，清理前确认 | "磁盘满了" |
| [ssh-hardening](skills/ssh-hardening/SKILL.md) | SSH 加固：密钥登录、关密码/root、爆破检查、防锁死 | "SSH 被爆破了" |
| [nginx-reverse-proxy](skills/nginx-reverse-proxy/SKILL.md) | nginx 反代新站点：证书、http2、websocket、回滚 | "把服务挂到域名上" |
| [renewal-tracker](skills/renewal-tracker/SKILL.md) | 服务器/域名/订阅到期管理与续费决策 | "哪些快到期了" |

## 安装

技能是纯 Markdown 文件，不绑定某个智能体。把 `skills/` 下需要的技能目录复制到你的智能体的技能目录即可，例如：

```bash
git clone https://github.com/Mocisco/homelab-agent-skills.git
cp -r homelab-agent-skills/skills/* <你的智能体技能目录>/
```

不同智能体的技能目录位置不同，请查各自文档。只装你需要的技能也可以，每个技能独立、自包含：每个 SKILL.md 都写明了所需权限、适用系统、危险操作和审批步骤，不依赖本 README 的约定。

## 安全原则

所有技能共同遵守：

1. **只读优先**：巡检类操作不擅自重启、删除、修改
2. **破坏性操作先确认**：删除、恢复、关登录方式之前，先把计划和影响说清，等用户点头
3. **改配置先备份**：备份文件带日期，出问题能一键回滚
4. **验证后再报告**：不看"我改了"看"生效值"；备份要验证能恢复，登录方式要实测
5. **不泄露敏感信息**：日志、环境变量、备份文件不外传、不进 Git、不贴聊天
6. **正常静默**：定时巡检没异常就不打扰

## 校验、测试与示例

仓库自带自动校验和隔离测试（仅 Python 标准库）：

```bash
python3 scripts/validate.py   # 查 frontmatter、四节齐全、无真实 IP/邮箱/令牌
python3 tests/run_tests.py    # 临时目录模拟备份-校验-清理顺序 + 校验脚本自测
```

push/PR 时 GitHub Actions 会自动运行这两项。组合巡检的输出长什么样，见脱敏示例 [examples/inspection-report.example.md](examples/inspection-report.example.md)（虚构数据）。

## v0.2 变更摘要

不堆技能数，修真实问题：备份先校验后清理旧备份、禁止打包正在写入的 SQLite 原文件；Docker 交互式 prune 不是 dry-run，给出只读预检；日志轮转需重建容器才生效；SSH 纯密钥需同时关键盘交互认证并查 Match 块、新会话实测；每个技能独立写明权限/适用系统/危险操作/审批。详见 [CHANGELOG.md](CHANGELOG.md)。

## 贡献

欢迎补充新技能或改进现有手册，见 [CONTRIBUTING.md](CONTRIBUTING.md)。原则：来自真实运维经验、步骤可验证、不包含任何真实服务器信息。

## 许可证

MIT，见 [LICENSE](LICENSE)。

---

## English

**homelab-agent-skills** is a pack of Agent Skills for running your own self-hosted services with an AI agent. Each skill is a `SKILL.md` runbook distilled from real homelab operations, with an emphasis on operational discipline: back up before editing configs, verify key login before disabling password auth, list before deleting, and prove a backup restores before trusting it.

### Skills

| Skill | What it does |
|---|---|
| [docker-health-check](skills/docker-health-check/SKILL.md) | Container health inspection: status, restart counts, resources, log anomalies |
| [service-backup](skills/service-backup/SKILL.md) | Automated backups for critical services (password vaults, volumes), retention, restore verification |
| [disk-cleanup](skills/disk-cleanup/SKILL.md) | Disk space governance: Docker images/logs, journal, confirm-before-delete |
| [ssh-hardening](skills/ssh-hardening/SKILL.md) | SSH hardening: key-only login, disable password/root, brute-force checks, lockout prevention |
| [nginx-reverse-proxy](skills/nginx-reverse-proxy/SKILL.md) | nginx reverse proxy sites: certificates, http2, websockets, config test and rollback |
| [renewal-tracker](skills/renewal-tracker/SKILL.md) | Expiry tracking for servers, domains, and subscriptions; renewal decisions |

### Install

Skills are plain Markdown and agent-agnostic. Copy the skill folders you want into your agent's skills directory:

```bash
git clone https://github.com/Mocisco/homelab-agent-skills.git
cp -r homelab-agent-skills/skills/* <your-agent-skills-dir>/
```

### Validation, tests, example

```bash
python3 scripts/validate.py   # frontmatter, required sections, no real IP/email/token
python3 tests/run_tests.py    # isolated backup-ordering simulation + validator self-test
```

Both run in GitHub Actions on push/PR. See [examples/inspection-report.example.md](examples/inspection-report.example.md) for a sanitized sample report, and [CHANGELOG.md](CHANGELOG.md) for the v0.2 fixes (verify-then-clean backups, prune is not a dry-run, SSH keyboard-interactive/Match checks, per-skill permissions and approval steps).

### Safety principles

Read-only by default; destructive actions require user confirmation; back up configs before editing; verify effective state before reporting success; never leak secrets, logs, or backups; scheduled checks stay silent when everything is healthy.

### License

MIT. See [LICENSE](LICENSE).
