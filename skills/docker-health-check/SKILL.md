---
name: docker-health-check
description: 自托管 Docker 容器健康巡检。当用户说"检查一下容器/服务状态""服务器还正常吗""哪个服务挂了"，或定时巡检、重启后验证、部署后验收时使用。覆盖容器状态、重启次数、资源占用、日志异常与 healthy 判断，只读检查不擅自重启。
---

# Docker 容器健康巡检

## 适用场景

- 用户问服务/容器是否正常、某个应用打不开需要先定位
- 服务器重启、升级、迁移之后的验收检查
- 定时巡检，正常静默、异常才报告

## 安全要求

- 本技能是**只读检查**。发现异常先报告，不要擅自重启、重建或删除容器；用户确认后才动手。
- 报告里不要贴容器环境变量（`docker inspect` 的 Env 里常有密码和令牌），只摘需要的字段。
- 不要把容器日志整段转发给第三方；日志可能含账号、路径、请求参数。只摘错误行并脱敏。

## 权限、系统、风险与审批

- **所需权限**：能运行 `docker ps/inspect/stats/logs` 的用户（docker 组或 sudo；docker 组等同 root，只给可信账号）。宿主机指标普通用户即可，`ss -tlnp` 看进程名需 sudo。
- **适用系统**：Linux（Debian/Ubuntu 优先）+ Docker Engine 20+，compose 与裸 `docker run` 均适用。Docker Desktop 宿主机指标命令不同，需另行适配。
- **危险操作**：本技能无写操作。重启/重建/删除容器、删镜像或卷、改 compose、清空日志都不属于巡检；输出 `docker inspect` 全量 JSON 可能泄露 Env 中的密码令牌，只摘字段。
- **审批步骤**：① 巡检可直接执行，异常先报告证据与建议。② 任何修复先说明影响范围，用户确认后执行，或转交对应技能走其审批流程。③ 修复后重新巡检验证再报告。

## 操作步骤

### 1. 全局状态

```bash
docker ps -a --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
```

逐个看 Status：

- `Up ... (healthy)`：正常
- `Up ... (unhealthy)`：进程在但健康检查失败，重点排查
- `Restarting`：在反复崩溃重启，看日志
- `Exited (...)`：已退出，看退出码和日志尾部
- 没有 `(healthy)` 字样不代表异常，很多镜像没配 healthcheck，要结合日志和端口判断

### 2. 重启次数

```bash
docker inspect -f '{{.Name}} restarts={{.RestartCount}} started={{.State.StartedAt}}' $(docker ps -aq)
```

- RestartCount 持续增长 = 容器在悄悄反复重启，`docker ps` 看着是 Up 其实不稳定
- StartedAt 很新但用户没重启过 = 最近崩过

### 3. 资源占用

```bash
docker stats --no-stream --format 'table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.MemPerc}}'
df -h / ; free -h
```

- 内存接近上限（MemPerc > 90%）的容器有 OOM 风险
- 磁盘使用率 > 85% 时转到 disk-cleanup 技能处理，不要在巡检里顺手删东西

### 4. 日志异常

```bash
docker logs --tail 100 <容器名> 2>&1 | grep -iE 'error|fatal|panic|exception|denied|timeout' | tail -20
```

- 只看最近日志；老错误可能已经恢复，结合时间判断
- 没有匹配不等于没问题，再看一眼尾部 20 行原文确认服务在正常输出

### 5. 端口与可达性

```bash
ss -tlnp | head -30
curl -sI --max-time 5 http://127.0.0.1:<端口>/ | head -5
```

- 容器 Up 但端口没监听 = 应用没真正起来
- 本机 curl 通、外部不通 = 防火墙或反代问题，转 nginx-reverse-proxy 技能排查

## 判断标准

| 信号 | 结论 |
|---|---|
| Up + healthy + 日志无新错误 | 正常 |
| Up 但 unhealthy | 应用层故障，查日志和 healthcheck 命令本身 |
| RestartCount 在涨 | 反复崩溃，查 OOM（`dmesg \| grep -i oom`）和配置 |
| Exited 非 0 退出码 | 崩溃，看日志尾部 |
| Exited 0 且是一次性任务容器 | 正常结束，不用报异常 |

## 报告格式

先一句话结论（全部正常 / X 个异常），再逐个异常容器给：状态、证据（关键日志行）、建议动作。正常容器一笔带过，不要刷屏。定时巡检时全部正常就静默，不要发"一切正常"的通知打扰用户。

## 常见坑

- `docker ps` 只看 Up 就报正常，漏掉 unhealthy 和反复重启——必须查 RestartCount
- healthcheck 探的是容器内端口，应用改了端口没改 healthcheck，会一直 unhealthy 但服务其实可用
- 容器时间与宿主机时区不一致，日志时间对不上，判断"最近错误"时先确认时区
- `docker stats` 第一次采样 CPU 可能虚高，看趋势不要看单点
- 日志文件本身可能巨大，`docker logs` 前先 `--tail`，不要全量输出

## Risk（风险）

本技能只读，无写操作风险；主要风险是信息泄露——`docker inspect` 全量输出含 Env 里的密码令牌，日志含账号与请求参数。

## Approval（审批）

巡检可直接执行；重启/重建/删除容器等任何修复先报告证据与影响，用户确认后执行或转交对应技能。

## Rollback（回滚）

只读检查无需回滚；修复动作的回滚按对应技能（部署/清理）的方案执行，修复后重新巡检验证。
