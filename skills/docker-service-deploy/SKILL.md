---
name: docker-service-deploy
description: 用 Docker Compose 在单台 VPS 上部署自建服务。当用户说"帮我部署一个新服务""把这个应用用 compose 跑起来""升级后怎么退回去"，或首次上线、更新和回滚时使用。
---

# Docker 服务部署

## 适用场景

- 在一台 VPS 上新建独立的 Compose 项目，通过同机 nginx 提供 HTTPS 访问
- 更新已有服务，验证新版本，失败时恢复旧版本和配套数据

## 安全要求

- Web 端口只绑定宿主机 `127.0.0.1`，对外访问走反代。数据库只走项目内部网络，不发布端口。管理后台端口禁止直连公网，与前台共用端口时限制管理路径访问。
- **默认口令必须改**。首次启动前设置独立强口令；只能启动后修改的，先通过本机或 SSH 隧道完成初始化，确认默认口令失效后才开通反代。
- 环境变量放项目的 `.env`（600），数据目录设 700。部署目录放在 Git 仓库外，若单独管理配置，先把 `.env` 和数据目录加入 `.gitignore`，确认未被跟踪。不要提交凭据或转发完整配置和原始日志。

## 权限、系统、风险与审批

- **所需权限**：能读写项目目录、运行 Docker 和 Compose（docker 组等同 root）。创建受限目录、调整属主和修改 nginx 配置按需用 sudo。
- **适用系统**：Linux VPS（Debian/Ubuntu 优先），Docker Engine 28.0.0 或更高版本、Compose v2 或更高版本插件、ss、curl，nginx 运行在宿主机。
- **危险操作**：覆盖已有部署、停机或重建容器、数据库迁移、开放外部访问、恢复覆盖数据、删除容器或数据卷。
- **审批步骤**：① 先只读检查，列出项目、镜像版本、目录、端口、域名和访问限制，用户确认后再部署。② 中断服务、覆盖已有部署或删除容器、数据卷前，逐项说明对象、影响、备份和回滚方案，必须先获用户明确审批。③ 恢复数据前另行确认恢复时间点、覆盖范围和可能丢失的新增写入。

## 操作步骤

### 1. 部署前检查

```bash
docker version
docker compose version
docker compose ls -a
docker ps -a --format 'table {{.Names}}\t{{.Ports}}'
df -h
free -h
ss -ltn
```

服务端低于 28.0.0 时停止部署，旧版发布到回环地址的端口仍可能被同一二层网络上的其他主机访问。核对 Docker 客户端和服务端、Compose 版本是否满足镜像要求。检查镜像和数据所在分区，给备份、更新时的新旧镜像和内存峰值留余量。确认项目名、目录、域名和宿主机端口未被占用；有冲突先停下来确认，不要停掉别人的服务腾端口。

### 2. 准备目录和 compose.yaml

以虚构服务 `paperbox` 为例。按实际镜像文档替换镜像地址、固定版本标签、环境变量名、容器端口和挂载路径，不用 `latest` 或省略标签。以下命令只用于已确认不存在的新目录：

```bash
umask 077
mkdir /srv/paperbox && cd /srv/paperbox && mkdir config data && touch .env
```

确认创建成功。按容器进程的 UID/GID 设置 `data/` 属主，保证它可写。按应用要求准备 `config/`，确保容器进程能进入目录并读取配置文件。在 `.env` 填好 `PAPERBOX_ADMIN_PASSWORD`。新口令用密码管理器生成，按应用允许的字符集排除反斜杠和单引号，避免末尾反斜杠转义结束引号。值用单引号包裹，防止 `$` 触发变量替换。在项目目录保存 `compose.yaml`：

```yaml
services:
  paperbox:
    image: registry.example.com/paperbox:1.4.2
    restart: unless-stopped
    ports:
      - "127.0.0.1:18080:8080"
    volumes:
      - ./data:/app/data
      - ./config:/app/config:ro
    environment:
      ADMIN_PASSWORD: "${PAPERBOX_ADMIN_PASSWORD:?请在 .env 设置独立强口令}"
    cpus: 0.5
    mem_limit: 512m
    logging:
      driver: json-file
      options:
        max-size: "10m"
        max-file: "3"
```

`unless-stopped` 保留手动停机状态。按服务负载调整 CPU、内存上限和日志轮转大小、份数。应用直接写到数据目录的日志需另行轮转。

### 3. 拉取镜像并启动

在项目目录执行，任一步失败就停止。用静默校验避免打印展开后的口令：

```bash
docker compose config -q &&
docker compose pull &&
docker compose up -d
```

### 4. 上线验证

```bash
docker compose ps -a
docker compose logs --tail 50 paperbox
curl -sS --max-time 5 -o /dev/null -w '%{http_code}\n' http://127.0.0.1:18080/
```

1. 确认端口只映射到回环地址，容器稳定运行、日志无启动或迁移错误，本机返回预期状态码。反复重启或 unhealthy 按 `docker-health-check` 排查，本机验证失败先别开放入口。
2. 确认口令和访问限制生效，按 `nginx-reverse-proxy` 审批并配置 HTTPS，后端指向 `http://127.0.0.1:18080`。
3. 从外部客户端运行 `curl -sS --max-time 10 -o /dev/null -w '%{http_code}\n' https://paperbox.example.com/`，核对证书和预期响应，再用浏览器验证登录、关键功能和管理路径访问限制。报告版本、端口、本机与外部验证结果，未验证项单列。

### 5. 更新

先用 `docker compose ls -a` 和原部署记录核对项目名、工作目录和完整启动参数。更新、回滚和验收的所有项目命令（包括第 3、4 步）都要沿用原项目名和参数。比如原部署用了覆盖文件，就把 `docker compose` 替换为 `docker compose -p paperbox -f compose.yaml -f compose.prod.yaml`，保留原文件顺序及原有的 `--env-file`、`--profile` 等选项。无法确认时停止更新。

1. 核对升级路径和迁移要求。获批后暂停写入，按 `service-backup` 备份数据库、数据卷、配置目录、全部 Compose 文件（含覆盖文件）、环境文件和反代配置，验证可恢复后再继续。
2. 用 `docker compose images` 记录旧镜像标签和 ID，保留旧镜像，核对旧标签仍对应原 ID。记录原项目名、项目目录、挂载源、卷名和配套备份时间点。
3. 修改为新版本标签，重复第 3、4 步，核对原有数据可读、功能正常后再恢复写入。校验或拉取失败且旧容器仍正常时，恢复原配置并验证旧服务。启动失败（可能已替换旧容器）或上线验证失败，立即按下面步骤回滚。

## 回滚

- **首次部署失败**：按获批方案撤销本次反代变更，执行 `docker compose stop`，保留容器、配置和数据供排查。不要用 `down -v` 清场。
- **更新失败**：暂停入口和写入，按获批方案停止新版本，另存当前数据。单独获批后按以下顺序恢复：
  1. 将失败版本的配置和数据移到独立位置保留。按原路径准备空的项目目录和绑定目录，恢复升级前的 Compose 文件、`.env`、配置、数据库和附件。若使用命名卷，另建空卷恢复数据并在回滚配置中显式指定恢复卷，保留失败版本的卷。禁止把备份直接解压到仍有新版文件的目录或卷。
  2. 核对数据内容、挂载源、权限及旧镜像 ID，发现空卷或路径不符立即停止。
  3. 确认全部覆盖文件和环境文件均已恢复，沿用上面记录的完整参数依次执行 Compose 的 `config -q` 和 `up -d --pull never`。成功后恢复原反代配置，重复第 4 步并核对旧数据，验证通过后恢复流量和写入。

## 常见坑

- Shell 中同名变量会覆盖 `.env` 的插值，启动前检查变量来源，不要把值打印到报告里
- 改了镜像标签或环境变量只执行 `restart` 不会应用新配置，要用 `up -d` 重建受影响的容器
- 新版启动时可能自动升级数据库结构，直接让旧镜像读迁移后的库可能再次失败

## Risk（风险）

覆盖已有部署、数据库迁移、开放外部访问都可能造成数据丢失或服务裸奔公网；默认口令未改就开通反代等于公开后台。

## Approval（审批）

部署前列项目/镜像版本/目录/端口/域名/访问限制，用户确认后再动手；中断服务、删容器或数据卷逐项单独批准。

## Rollback（回滚）

首次部署失败停容器保留数据排查，不用 `down -v`；更新失败恢复升级前的 compose、.env 与数据到空目录/空卷，验证旧数据后再恢复流量。
