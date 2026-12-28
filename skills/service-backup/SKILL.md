---
name: service-backup
description: 自托管关键服务数据自动备份。当用户说"给密码库/服务做备份""备份一下数据""怕数据丢"，或新部署重要服务、升级/迁移前、检查备份是否真的可用时使用。覆盖 vaultwarden 类密码库、Docker 数据卷、保留策略与恢复验证。
---

# 关键服务数据自动备份

## 适用场景

- 密码库（vaultwarden 等）、笔记、相册、数据库等丢了就找不回的服务
- 服务升级、迁移、换机器之前的保险备份
- 定期检查已有备份是否真的能恢复

## 安全要求

- **备份文件包含全部敏感数据**（密码库备份 = 全部密码）。备份目录权限设 700，文件 600；不要把备份传到公开网盘、不要贴进聊天、不要提交到 Git。
- 备份脚本里不要硬编码密码；需要凭据时用环境文件（权限 600）或密钥。
- **顺序不可颠倒**：先完成新备份 → 做完整性校验/可恢复验证 → 验证通过后才清理过期旧备份。校验失败时保留全部旧备份并报错，绝不先删旧的再发现新的坏了。
- **禁止直接打包正在写入的 SQLite 原文件**（含 `-wal`/`-shm` 伴随文件）：拷到一半的库可能损坏且不易察觉。必须先用 `.backup`/`VACUUM INTO` 生成一致性快照，只把快照打进归档。
- 恢复操作是破坏性的：恢复前先把当前数据再备份一份，并得到用户确认。

## 权限、系统、风险与审批

- **所需权限**：读服务数据目录与数据库文件（常需 sudo 或服务所属用户）；写备份目录。异地备份凭据放权限 600 的环境文件，不写进脚本和 Git。
- **适用系统**：Linux（Debian/Ubuntu 优先）+ bash + cron 或 systemd timer；SQLite 需 `sqlite3`。PostgreSQL/MySQL 把快照换成 `pg_dump`/`mysqldump`，顺序原则不变。
- **危险操作**：删除过期备份（不可逆）；恢复覆盖线上数据；把备份传到第三方/公开位置；直接打包正在写入的 SQLite 原文件。
- **审批步骤**：① 首次建立备份、改保留策略或备份目标，先说明范围、保留天数、存放位置，用户确认后实施。② 例行备份按已批准脚本运行；脚本逻辑变更重新确认并手动试跑一轮。③ 删除旧备份只允许在新备份校验通过之后，且只删本技能管理、命名符合约定、超出已批准保留期的文件。④ 恢复单独确认：说明覆盖范围、当前数据已另行备份、预计停机时间。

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

顺序固定为四步，任何一步失败都停在原地、保留全部旧备份：

1. **生成新备份**：SQLite 用 `.backup` 生成一致性快照；数据目录打包时排除 SQLite 原文件及 `-wal`/`-shm`，只归档快照与附件等静态文件。
2. **完整性校验**：文件大小不为 0；压缩包能列出内容（`tar -tzf`）；SQLite 快照 `PRAGMA integrity_check;` 返回 `ok`，关键表行数与线上大致一致。
3. **可恢复验证**（至少抽查）：把新备份解到临时目录确认能打开，条件允许时起临时容器验证能登录、数据在。
4. **清理过期旧备份**：只有第 2 步（及当次要求的第 3 步）全部通过后，才按保留策略删除过期文件。

首次运行或升级时，在定时任务中设置 `EXPECTED_TABLE`，填入已确认的关键业务表名（例如 `users`）。未配置时脚本会退出。表存在只能验证基本结构，仍需核对业务数据和恢复结果。

```bash
#!/usr/bin/env bash
set -euo pipefail
umask 077
if [[ ! ${EXPECTED_TABLE:-} =~ ^[a-zA-Z_][a-zA-Z0-9_]*$ ]]; then
  echo "Set EXPECTED_TABLE to a simple SQL identifier" >&2
  exit 1
fi
BACKUP_DIR="${BACKUP_DIR:-$HOME/backups/<service>}"
DATA_DIR="${DATA_DIR:-/path/to/data}"
RETENTION_DAYS="${RETENTION_DAYS:-7}"
DB="$DATA_DIR/db.sqlite3"
if [[ ! -f "$DB" || ! -s "$DB" || ! -r "$DB" ]]; then
  echo "Missing, empty or unreadable database: $DB" >&2
  exit 1
fi
mkdir -p "$BACKUP_DIR"; chmod 700 "$BACKUP_DIR"
STAMP=$(date +%Y%m%d-%H%M%S)
SNAP="$BACKUP_DIR/db-$STAMP.sqlite3"
ARCHIVE="$BACKUP_DIR/data-$STAMP.tar.gz"

# 1) 生成新备份：SQLite 一致性快照（禁止 cp/打包正在写入的原文件及 -wal/-shm）
sqlite3 -readonly "$DB" ".backup '$SNAP'"
# 打包附件等静态文件，排除 SQLite 原文件与伴随文件，快照单独保留
tar -czf "$ARCHIVE" -C "$DATA_DIR" \
  --exclude='db.sqlite3' --exclude='db.sqlite3-wal' --exclude='db.sqlite3-shm' .
chmod 600 "$SNAP" "$ARCHIVE"

# 2) 完整性校验：每项单独判断。不要写成 test -s A && test -s B——
#    && 左侧失败在 set -e 下不退出脚本，校验会被跳过。
if [ ! -s "$SNAP" ]; then echo "snapshot empty: $SNAP" >&2; exit 1; fi
if [ ! -s "$ARCHIVE" ]; then echo "archive empty: $ARCHIVE" >&2; exit 1; fi
tar -tzf "$ARCHIVE" > /dev/null
if [ "$(sqlite3 -readonly "$SNAP" 'PRAGMA integrity_check;')" != "ok" ]; then
  echo "integrity_check failed: $SNAP" >&2; exit 1
fi

# 结构完整的空库或其他服务的数据库也可能通过 integrity_check。
tables=$(sqlite3 -readonly "$SNAP" "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='$EXPECTED_TABLE' COLLATE NOCASE;")
if [[ "$tables" != 1 ]]; then
  echo "Expected table missing: $EXPECTED_TABLE" >&2
  exit 1
fi

# 3) 可恢复验证（抽查）：解到临时目录确认可读
TMP=$(mktemp -d); tar -xzf "$ARCHIVE" -C "$TMP"; rm -rf "$TMP"

# 4) 校验全部通过后，才清理过期旧备份。只删本技能管理、文件名严格
#    匹配 db-YYYYMMDD-HHMMSS.sqlite3 / data-YYYYMMDD-HHMMSS.tar.gz
#    时间戳格式且超出保留期的文件。不要用 db-*.sqlite3 这类宽松匹配：
#    db-manual.sqlite3 等手动备份会被误删。手动命名、改名或格式不符
#    的文件一律不碰。（-regextype 为 GNU find 写法，Linux 可用。）
find "$BACKUP_DIR" -maxdepth 1 -type f -regextype posix-extended \
  \( -regex '.*/db-[0-9]{8}-[0-9]{6}\.sqlite3' \
     -o -regex '.*/data-[0-9]{8}-[0-9]{6}\.tar\.gz' \) \
  -mtime +"$RETENTION_DAYS" -delete
```

- `set -euo pipefail`：任何一步失败立刻停，旧备份全部保留；失败时生成的新文件留在原地供排查，不要当作可用备份
- 文件名带时间戳，方便判断新鲜度；清理严格匹配 `db-YYYYMMDD-HHMMSS.sqlite3` / `data-YYYYMMDD-HHMMSS.tar.gz` 格式，`db-manual.sqlite3` 这类手动备份、改名文件不会被自动删除
- 用 cron 或 systemd timer 定时，选凌晨低峰；脚本失败要能被发现（写日志，或失败时发通知）

## 保留策略

- 日备份保留 7 天，周备份保留 4 周，重要服务再留一份月备份
- 至少一份备份不在同一台机器上（另一台服务器、家里 NAS、加密后传对象存储）。同机备份防误删，不防整机丢失
- 异地备份必须加密（age、gpg 或 restic/borg 这类自带加密的工具）

## 恢复验证

定期（至少每季度）验证一次备份能恢复：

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
- 清理范围写错把备份删光：`find` 必须限定目录层级并严格匹配时间戳文件名（宽松的 `db-*.sqlite3` 会误删手动备份），启用前先去掉 `-delete` 看候选清单

## Risk（风险）

备份文件含全部敏感数据，泄露等于密码库泄露；先删旧备份再发现新备份损坏会无备份可用；直接打包写入中的 SQLite 可能得到损坏库。

## Approval（审批）

首次建立、改保留策略或备份目标先经用户确认；删旧备份只在新备份校验通过后、且只删本技能管理并超保留期的文件；恢复单独确认。

## Rollback（回滚）

恢复前先备份当前数据，停服务后用已验证的快照覆盖，启动后核对业务表与登录；校验失败的备份绝不用于覆盖。
