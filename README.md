# homelab-agent-skills

[English](#english)

一套给 AI Agent 使用的自托管运维技能，适用于个人 VPS 和 Homelab。

我平时会用 AI 帮忙管理几台 VPS。命令本身不难，麻烦的是它有时会跳过备份、误判容器状态，或者改完配置就直接重启。

于是我把常用的运维流程整理成六个 Skill，自己复用，也分享给有类似需求的人。

## 包含哪些技能

| Skill | 用途 |
| --- | --- |
| [docker-health-check](skills/docker-health-check/SKILL.md) | 检查容器状态、重启次数、资源占用和日志 |
| [service-backup](skills/service-backup/SKILL.md) | 备份数据库及数据卷，校验备份和管理保留策略 |
| [disk-cleanup](skills/disk-cleanup/SKILL.md) | 找出磁盘占用，确认清理范围后再操作 |
| [ssh-hardening](skills/ssh-hardening/SKILL.md) | 加固 SSH，避免修改登录配置后无法连接 |
| [nginx-reverse-proxy](skills/nginx-reverse-proxy/SKILL.md) | 配置反向代理、HTTPS 和 WebSocket |
| [renewal-tracker](skills/renewal-tracker/SKILL.md) | 管理服务器、域名和订阅的到期时间 |

## 安装

这些技能以独立的 `SKILL.md` 文件提供，不需要运行常驻服务。

```bash
git clone https://github.com/Mocisco/homelab-agent-skills.git
```

将 `skills/` 下需要的技能目录复制到你的 Agent 技能目录。Claude Code、Codex 等支持 Agent Skills 的工具可以按各自的安装方式使用。

只安装需要的技能即可。执行运维任务前，Agent 仍需要获得相应的服务器访问权限。

## 怎么用

安装后，直接向 Agent 描述任务，例如：

- 检查一下 Docker 容器有没有反复重启。
- 看看服务器磁盘空间都被什么占用了，先别删东西。
- 检查密码库的备份还能不能恢复。
- 帮我制定 SSH 加固方案，先确认密钥登录可用。
- 提醒我下个月有哪些服务器和域名要续费。

[查看巡检报告示例](examples/inspection-report.example.md)（虚构数据）。

## 关于安全

这些 Skill 默认先检查再操作。涉及删除数据、修改配置或中断服务时，应先说明影响并获得确认；改动前保留备份，改动后检查是否生效。

Skill 本身只是给 Agent 的操作手册，不能替代系统权限控制，也不能保证 Agent 一定遵循所有步骤。请不要在生产服务器上给 Agent 无限制的 root 权限。

## 校验与测试

```bash
python3 scripts/validate.py
python3 tests/run_tests.py
```

校验脚本检查技能格式、必要章节及常见敏感信息特征。测试分两部分：一部分在临时目录中模拟 SQLite 备份流程；另一部分把 service-backup 技能里的 Bash 示例提取出来实际运行，覆盖正常、损坏快照、空快照和归档失败，验证失败时旧备份不会被清理，手动命名的备份也不会被过期清理误删。缺测试依赖时测试直接失败，不会跳过。

GitHub Actions 已配置为在 push 和 PR 时运行上述检查。目前尚未覆盖全部技能的真实服务器集成测试，使用前请结合自己的系统和服务配置确认。

版本变更见 [CHANGELOG.md](CHANGELOG.md)。

## 贡献

如果你发现命令不适用、遗漏了安全检查，或者有更好的运维流程，欢迎提交 Issue 或 PR。

请不要在提交内容中包含真实服务器地址、账号、密码或令牌。详见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## English

A collection of Agent Skills for managing personal VPS instances and self-hosted services.

I use AI agents to help manage my own servers. These runbooks capture the checks and precautions I want an agent to follow before making changes.

The repository contains six skills: Docker health checks, service backups, disk cleanup, SSH hardening, Nginx reverse proxy configuration, and renewal tracking.

### Installation

```bash
git clone https://github.com/Mocisco/homelab-agent-skills.git
```

Copy the desired folders from `skills/` to your agent's skills directory. Follow your agent's installation documentation.

### Safety and testing

The skills prioritize inspection, explicit approval for destructive changes, backups, and verification. They are instructions, not an enforcement mechanism or a replacement for least-privilege access.

Run `python3 scripts/validate.py` and `python3 tests/run_tests.py` to check the repository. The tests cover skill validation, an isolated backup-flow simulation, and actually executing the service-backup Bash example in a temporary directory (healthy run, corrupt snapshot, empty snapshot, archive failure), asserting old and manually named backups survive. Missing test dependencies fail the run instead of skipping. This is not full production integration testing.

See the [example report](examples/inspection-report.example.md), [changelog](CHANGELOG.md), and [contribution guide](CONTRIBUTING.md).

## License

[MIT](LICENSE)
