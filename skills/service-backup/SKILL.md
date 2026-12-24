---
name: service-backup
description: 自托管关键服务数据自动备份。当用户说"给密码库/服务做备份""备份一下数据""怕数据丢"，或新部署重要服务、升级/迁移前、检查备份是否真的可用时使用。覆盖 vaultwarden 类密码库、Docker 数据卷、保留策略与恢复验证。
---

# 关键服务数据自动备份

## 适用场景

- 密码库（vaultwarden 等）、笔记、相册、数据库等丢了就找不回的服务
- 服务升级、迁移、换机器之前的保险备份
- 定期检查已有备份是否真的能恢复

## 安全红线

- **备份文件包含全部敏感数据**（密码库备份 = 全部密码）。备份目录权限设 700，文件 600；不要把备份传到公开网盘、不要贴进聊天、不要提交到 Git。
- 备份脚本里不要硬编码密码；需要凭据时用环境文件（权限 600）或密钥。
- 删除旧备份前确认新备份已成功生成且大小正常；保留策略自动删的也要先验证过一轮。
- 恢复操作是破坏性的：恢复前先把当前数据再备份一份，并得到用户确认。

## 先搞清备份什么

按服务类型分三类，方法不同：

1. **单文件数据库类**（vaultwarden 的 SQLite、各类应用的 .db 文件）：不能直接 cp 正在写入的文件，可能拷到一半损坏。用数据库自带的一致性备份方式，如 SQLite 的 `.backup` 命令或 `VACUUM INTO`。
2. **Docker 数据卷 / 绑定目录**：整个目录打包。注意有些服务运行时文件被锁，先停服务或用应用自带的导出功能。
3. **compose 配置本身**：`docker-compose.yml`、`.env`、反代配置。这些小文件丢了重建很痛苦，一并纳入备份，但注意 `.env` 含密钥，按敏感数据对待。

先盘点再动手：

```bash
docker volume ls
docker inspect -f '{{.Name}} {{range .Mounts}}{{.Source}} -> {{.Destination}} {{end}}' $(docker ps -q)
```

## 备份脚本要点

一个合格的自动备份脚本至少包含：

```bash
#!/usr/bin/env bash
set -euo pipefail
BACKUP_DIR="$HOME/backups/<service>"
mkdir -p "$BACKUP_DIR"; chmod 700 "$BACKUP_DIR"
STAMP=$(date +%Y%m%d-%H%M%S)

# 例：SQLite 一致性备份（vaultwarden 类）
sqlite3 /path/to/db.sqlite3 ".backup '$BACKUP_DIR/db-$STAMP.sqlite3'"
# 连同附件/图标等数据目录一起打包
tar -czf "$BACKUP_DIR/data-$STAMP.tar.gz" -C /path/to/data .

chmod 600 "$BACKUP_DIR"/*-"$STAMP".*
# 保留最近 7 天，更早的删除
find "$BACKUP_DIR" -type f -mtime +7 -delete
```

- `set -euo pipefail`：任何一步失败立刻停，不要生成半截备份还报成功
- 文件名带时间戳，方便判断新鲜度
- 备份后校验：文件大小不为 0、压缩包能列出内容（`tar -tzf`）、SQLite 能打开（`sqlite3 <文件> 'PRAGMA integrity_check;'`）
- 用 cron 或 systemd timer 定时，选凌晨低峰；脚本失败要能被发现（写日志，或失败时发通知），静默失败的备份等于没备份

## 保留策略

- 日备份保留 7 天，周备份保留 4 周，重要服务再留一份月备份
- 至少一份备份不在同一台机器上（另一台服务器、家里 NAS、加密后传对象存储）。同机备份防误删，不防整机丢失
- 异地备份必须加密（age、gpg 或 restic/borg 这类自带加密的工具）

## 恢复验证（最重要的一步）

没验证过恢复的备份不算备份。定期（至少每季度）做一次：

1. 把最新备份解到临时目录，不动线上数据
2. SQLite 跑 `PRAGMA integrity_check;`，确认返回 ok
3. 数一下关键表行数，和线上大致对得上
4. 条件允许时用备份起一个临时容器，确认能登录、数据在

验证结果报告给用户：备份时间、大小、完整性、恢复测试结论。

## 常见坑

- 直接 cp 运行中的 SQLite 文件，备份是损坏的，恢复时才发现
- 只备份数据库忘了附件目录（密码库的附件、图标不在库里）
- 备份脚本在跑但目标磁盘满了，每次都失败没人知道——巡检时要查最新备份的时间戳
- 备份了数据没备份 compose 配置和 `.env`，恢复时不知道原来怎么部署的
- 把备份放在容器数据卷里，删卷时一起没了
- 保留策略写错把所有备份删光：`find -delete` 的路径和天数先 dry-run（去掉 `-delete` 看输出）再启用
