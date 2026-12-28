---
name: disk-cleanup
description: 自托管服务器磁盘空间治理。当用户说"磁盘满了""空间不够""清理一下服务器"，或巡检发现磁盘使用率过高、Docker 占用过大时使用。覆盖 Docker 镜像/容器日志/journal 清理，清理前确认、清理后报告回收量。
---

# 磁盘空间治理

## 适用场景

- 磁盘使用率告警、服务因空间不足报错
- 长期运行的 Docker 主机例行瘦身
- 升级/迁移前腾空间

## 安全要求

- **先分析、后清理**：先报告空间被什么占了、计划删什么、预计回收多少，用户确认后再删。不要一上来就 prune。
- 绝不删除：正在运行容器的数据卷、数据库文件、备份文件、用户数据目录。`docker volume prune` 默认不碰在用卷，但"没在用"不等于"没用"——停掉的服务的数据卷可能还要恢复，删卷必须逐个点名确认。
- **Docker 的交互式 prune 不是 dry-run**：不加 `-f` 只是多一步确认提示，你一旦确认它就真的删，且提示里不列完整清单。真正的预检是先只读列出候选清单（见第二步），确认后再执行 prune。
- 清理前后都记录 `df -h`，报告实际回收量，不估算。

## 权限、系统、风险与审批

- **所需权限**：分析阶段普通用户 + docker 只读命令（`du` 看系统目录、读容器日志目录需 sudo）；清理阶段 sudo 与 docker 管理权限（docker 组等同 root）。
- **适用系统**：Linux（Debian/Ubuntu 优先，apt 命令仅 Debian 系）+ Docker Engine 20+ + systemd journal。其他发行版替换包管理器，Docker 部分通用。
- **危险操作**：`docker image prune -a`/`system prune`（不可逆，镜像可能已下架）；`docker volume prune`（可能删停机服务的唯一数据）；truncate 活跃容器日志（丢排障证据、偏移空洞）；`apt-get autoremove`（可能移除仍需要的内核/依赖）。备份、数据库、用户数据目录一律不在清理范围。
- **审批步骤**：① 先只读分析，报告占用构成、拟删清单、预计回收量。② 用户逐项确认后才删；卷逐个点名确认，不接受打包确认。③ 改日志轮转、重启 Docker 等影响全部容器的动作单独说明中断时间并确认窗口。④ 清理后 `df -h` 实测回收量并报告。

## 第一步：定位大户

```bash
df -h
docker system df
sudo du -xhd1 /var 2>/dev/null | sort -hr | head
journalctl --disk-usage
```

常见大户排序：Docker 旧镜像和构建缓存 > 容器日志 > journal > apt 缓存 > 旧内核 > 备份堆积。

## 第二步：逐项清理

### Docker 镜像与构建缓存

先预检（只读，不删任何东西），把候选清单给用户确认：

```bash
docker system df -v                       # 镜像/容器/卷/缓存各自占多少、哪些可回收
docker images -f dangling=true            # 悬空镜像候选
docker images --format '{{.Repository}}:{{.Tag}} {{.Size}} {{.CreatedSince}}'  # 全部镜像，人工核对哪些没容器在用
docker ps -a --format '{{.Names}} {{.Image}}'   # 哪些镜像正被容器（包括已停止的）引用
docker volume ls -f dangling=true         # 未被引用的卷候选（删卷逐个点名确认）
```

确认后再执行（注意：交互式确认不是 dry-run，确认即真删）：

```bash
docker image prune -a        # 删所有没被容器引用的镜像
docker builder prune         # 构建缓存
```

注意：`prune -a` 会删掉"暂时没在跑但以后要跑"的服务镜像，重新拉取要时间、有些镜像还可能下架。

### 容器日志

先看谁在吃：

```bash
sudo du -sh /var/lib/docker/containers/*/*-json.log | sort -hr | head
```

给 Docker 设日志上限：（`/etc/docker/daemon.json`）：

```json
{ "log-driver": "json-file", "log-opts": { "max-size": "10m", "max-file": "3" } }
```

生效条件要说清：`daemon.json` 的日志轮转是**容器创建时**读取的配置，改完重启 Docker 只对**新建**容器生效，**已有容器必须重建**（`docker compose up -d --force-recreate` 或删后重建）才会采用新上限。重建会中断服务，提前告知用户选时间，并逐个服务重建验证，不要一次性全重建。

已有的大日志文件不要直接 `rm`（容器还握着句柄，空间不释放）。`truncate -s 0 <日志文件>` 只能作为最后手段：它会立刻丢弃全部历史日志（排障证据没了），且应用若按文件偏移量续写可能产生空洞。用之前必须：先确认日志已无保留价值（或先摘录错误行）、用户明确同意、且已安排日志轮转+重建。优先顺序：配轮转 → 重建容器 → 观察新日志受控；磁盘已满到服务报错时才考虑 truncate 救急。

### journal 日志

```bash
sudo journalctl --vacuum-size=200M
```

在 `/etc/systemd/journald.conf` 设 `SystemMaxUse=200M`。

### 系统层面

```bash
sudo apt-get clean           # apt 包缓存
sudo apt-get autoremove      # 旧内核和无用依赖（先看清单再确认）
```

## 第三步：设置上限

清理后把上限设好：

- Docker 日志上限（见上）
- journal 上限（见上）
- 容器内存/日志相关的 compose 配置里加 `logging` 限制也可以
- 备份保留策略是否在生效（转 service-backup 技能检查）

## 报告格式

清理前：当前使用率、各大户占用、计划删除清单、预计回收。
清理后：实际回收量、新使用率、动了哪些配置防复发。数字用 `df` 实测，不用命令输出里的估算值冒充。

## 常见坑

- `docker system prune -a --volumes` 会连停机服务的卷一起删，不要无确认运行
- 删了日志文件但空间没回来：进程还握着已删除文件的句柄，`lsof +L1` 能找到，重启对应服务或改用 truncate
- 磁盘满的原因是某个服务在疯狂写日志/临时文件，只清理不找源头，过几天又满
- `du` 看到的占用和 `df` 对不上：已删除未释放的文件、或挂载点遮住了目录
- 清理时把唯一一份备份当"旧文件"删了：备份目录先排除，动之前问用户

## Risk（风险）

prune 与删卷不可逆：`image prune -a` 可能删掉已下架拉不回的镜像，`volume prune` 可能删停机服务的唯一数据，truncate 活跃日志丢排障证据。

## Approval（审批）

先只读报告占用构成与拟删清单，用户逐项确认后才删；数据卷逐个点名确认，不接受打包确认；重启 Docker 单独约窗口。

## Rollback（回滚）

删除无回滚。误删卷只能靠 service-backup 的备份恢复；因此清理前先确认关键服务有可恢复备份，日志类只 truncate 不删文件本身。
