---
name: cert-expiry-check
description: 服务器 TLS 证书到期检查。当用户说"证书还有几天过期""哪些证书快到期了""续完怎么还显示旧证书"，或定期巡检、换证后验收时使用。覆盖 nginx 引用的证书文件、certbot 管理的证书和指定域名端口的在线证书。
---

# TLS 证书到期检查

## 适用场景

- 提前找出临期、已过期或域名不匹配的证书
- 核对本机证书与用户实际访问时收到的证书

## 安全要求

- **默认只读**：查到期时间、剩余天数、颁发者和域名匹配情况，出报告后停下。只连接用户指定的域名和端口。
- 只读公有证书文件，跳过 `ssl_certificate_key` 和 `privkey.pem`。报告脱敏，不贴完整配置、证书或握手日志。

## 权限、系统、风险与审批

- **所需权限**：能读 nginx 配置和证书文件（受限目录和 certbot 清单可能需 sudo）；在线检查用普通用户，需能解析域名并连接目标端口。
- **适用系统**：Linux（Debian/Ubuntu 优先）+ Bash、GNU coreutils、OpenSSL 3.x。按来源选用 nginx、certbot，其他发行版核对目录布局。
- **危险操作**：续期可能触发部署钩子、改配置或重载服务；换错证书、改错路径或 reload nginx 可能影响多个站点。
- **审批步骤**：① 先报告异常、涉及站点、拟执行命令、钩子影响与回滚方案。② 续期（含试跑）、修改配置、重载 nginx 和回滚操作都须事先得到用户逐项明确批准，含自动触发的动作。③ 动手前备份涉及的全部配置，确认有可恢复的证书链、配套私钥和软链版本。每次 reload 前必须通过 `sudo nginx -t`，完成后复查文件和线上证书。

## 操作步骤

### 1. 列出待查证书

- **nginx**：从主配置开始，按 `include` 逐层查启用的文件。按 `server` 块记录 `server_name` 和每条 `ssl_certificate`，包括从上层继承的证书。下例用于定位指令，跨行、变量路径和自定义目录需另行核实。
- **certbot**：每次遍历当前配置目录下的 `live/*/fullchain.pem`（自定义 `--config-dir` 时替换下例路径），包括未挂到 nginx 的证书。已有清单的 `Certificate Path` 和 `Domains` 仅供交叉核对。目录无法完整读取时标“未核实”。刷新清单用 `sudo certbot certificates`，可能写日志和锁文件，先确认用户允许。

```bash
sudo grep -nE '^[[:space:]]*(include|server_name|ssl_certificate)[[:space:]]' \
  /etc/nginx/nginx.conf /etc/nginx/sites-enabled/* /etc/nginx/conf.d/*.conf
sudo find -L /etc/letsencrypt/live -mindepth 2 -maxdepth 2 -name fullchain.pem -print
```

### 2. 检查文件

在同一个 Bash 会话先定义函数。每份 PEM 取第一张（叶子证书），按预期访问的具体域名逐个检查，通配符站点用实际子域名。

```bash
check_cert() (
  set -euo pipefail
  export LC_ALL=C
  host=$1
  leaf=$(openssl x509 -outform PEM)
  end=$(openssl x509 -noout -enddate <<<"$leaf")
  expiry=$(date -u -d "${end#notAfter=}" +%s)
  now=$(date -u +%s)
  left=$((expiry - now))
  days=$((left / 86400))
  if (( left <= 0 )); then
    level=已过期
    days=0
  elif (( left <= 86400 )); then
    level=紧急
  elif (( left <= 7 * 86400 )); then
    level=临期
  elif (( left <= 30 * 86400 )); then
    level=预警
  else
    level=正常
  fi
  printf '%s 剩余整天=%d 到期分级=%s\n' "$end" "$days" "$level"
  # 部分版本的 OpenSSL 在域名不匹配时返回非零，保留到期分级和匹配结果。
  result=$(openssl x509 -noout -issuer -checkhost "$host" <<<"$leaf") || {
    [[ "$result" == *"does NOT match certificate"* ]] || exit 1
  }
  printf '%s\n' "$result"
)
```

```bash
check_cert app.example.com < /srv/example/tls/app.pem
sudo cat /etc/letsencrypt/live/app.example.com/fullchain.pem | check_cert app.example.com
```

### 3. 检查指定域名和端口

用 SNI 指定站点，限时 10 秒。先确认握手命令成功，再把证书交给同一函数。

```bash
(
  set -euo pipefail
  host=app.example.com
  port=8443
  chain=$(timeout 10 openssl s_client -connect "$host:$port" -servername "$host" \
    -showcerts </dev/null | sed -n '/^-----BEGIN CERTIFICATE-----$/,/^-----END CERTIFICATE-----$/p')
  check_cert "$host" <<<"$chain"
)
```

## 报告格式

- 每行列来源、文件或域名:端口、预期域名、颁发者、到期时间（GMT）、剩余整天、到期分级和域名匹配结果。
- 按剩余秒数分级：已到期立即报告，未到期按 ≤1 天紧急、≤7 天临期、≤30 天预警、其余正常。域名不匹配单独告警。
- 缺权限、解析失败、超时、握手失败或目标域名不明确时，对应项标“未核实”并注明原因，继续检查其他项。

## 回滚

只读检查无需回滚。变更失败时，按获批方案恢复全部受影响配置及仍有效的原证书链、配套私钥和软链指向，保留原权限。通过 `sudo nginx -t` 后按审批范围 reload，再用相同域名和端口复查。旧证书已失效或测试失败时停止并报告。

## 常见坑

- 不足一天显示 0 整天，是否过期看到期时刻；先核对系统时钟。
- `-checkhost` 看输出的 `does match` / `does NOT match`，不能只看退出码。域名匹配不代表证书链受信任。
- 本机文件已更新，线上仍可能由旧 nginx 进程、负载均衡或 CDN 提供另一份证书，分来源报告。

## Risk（风险）

续期钩子可能顺带改配置或重载 nginx，换错证书链/私钥配对会让多个站点同时报证书错误；只读检查本身不改任何文件。

## Approval（审批）

续期（含 --dry-run 试跑）、改证书路径、reload nginx 逐项经用户明确批准后才执行，自动触发的部署钩子同样算在批准范围内。

## Rollback（回滚）

恢复备份的配置、原证书链与软链指向，`nginx -t` 通过后 reload，再用相同域名端口复查线上证书；旧证书已过期则停下报告，不硬切。
