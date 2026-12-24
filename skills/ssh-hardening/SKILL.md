---
name: ssh-hardening
description: 自托管服务器 SSH 安全加固。当用户说"SSH 被爆破""关掉密码登录""服务器安全加固"，或新服务器上线、巡检发现大量登录失败时使用。覆盖密钥登录、关闭密码与 root 登录、爆破检查，强调改前备份、验证顺序与防锁死。
---

# SSH 安全加固

## 适用场景

- 新服务器上线后的第一件事
- 日志里大量登录失败、被扫端口爆破
- 密码登录还开着，想切到纯密钥

## 安全红线（防锁死高于一切）

- **顺序不能错**：先确认密钥登录能用 → 再关密码登录 → 最后验证。反过来做会把自己锁在门外，只能走服务商控制台救援。
- 改配置前备份：`sudo cp /etc/ssh/sshd_config /etc/ssh/sshd_config.bak-$(date +%Y%m%d)`
- 改完先 `sudo sshd -t` 测语法，通过了再 reload；reload 后**不要关当前会话**，另开一个新终端验证能登录，确认无误才退出旧会话。
- 云厂商镜像常有覆盖配置（如 `/etc/ssh/sshd_config.d/` 下的 cloud-init 文件），主配置改了却被覆盖文件顶掉——改完必须用 `sudo sshd -T | grep -E 'passwordauthentication|permitrootlogin'` 看最终生效值，不要只看自己改的文件。
- 不要把私钥贴进聊天或提交到 Git；公钥可以公开。

## 权限、适用系统、危险操作与审批

### 所需权限
- 服务器 sudo/root（改 sshd 配置、读认证日志、reload 服务）。
- 客户端能生成密钥并保留一个已登录会话；最好另有服务商控制台/VNC 等带外救援通道。

### 适用系统
- Linux（Debian/Ubuntu 优先，服务名 ssh；RHEL 系为 sshd）+ OpenSSH 8+。
- 云厂商镜像注意 `sshd_config.d/` 覆盖文件与 cloud-init 注入项。

### 危险操作
- 关闭密码/键盘交互登录：密钥没配好会把自己锁在门外。
- 改 `PermitRootLogin`、监听端口、防火墙放行范围：都可能切断管理通道。
- 删除或覆盖 `authorized_keys`、改家目录/.ssh 权限：可能使现有密钥失效。
- restart 而非 reload sshd：可能中断现有会话。

### 审批步骤（独立审批关卡，不可跳步）
1. 改前计划确认：向用户报告现状证据、拟改的每一项、预计影响、回滚方法，用户明确同意后才改。
2. 改前备份配置文件（带日期后缀），并记录备份路径。
3. 保留当前已登录会话不退出；所有验证在新开的会话里做。
4. 改后验证全部通过（见第三步验证清单）才报告完成；任一验证失败立即按回滚步骤恢复备份并 reload，再报告。
5. 关闭旧会话、删除备份等收尾动作在验证通过后进行。

## 第一步：检查现状

```bash
# 最终生效的配置
sudo sshd -T | grep -E '^(port|passwordauthentication|kbdinteractiveauthentication|challengeresponseauthentication|permitrootlogin|pubkeyauthentication|authenticationmethods)'
# 检查 Match 块：条件块可能对特定用户/IP 覆盖全局设置
sudo grep -rn -A3 '^Match' /etc/ssh/sshd_config /etc/ssh/sshd_config.d/ 2>/dev/null

# 最近登录失败次数（爆破程度）
sudo journalctl -u ssh --since "24 hours ago" | grep -c "Failed password"
# 或老系统：sudo grep -c "Failed password" /var/log/auth.log

# 有没有陌生成功登录
last -20
sudo journalctl -u ssh | grep "Accepted" | tail -20
```

发现不认识的成功登录记录：先报告用户，这已经是入侵事件，不要只做加固了事。

## 第二步：确保密钥登录可用

本机生成密钥（已有就跳过）：

```bash
ssh-keygen -t ed25519
ssh-copy-id -p <端口> <用户>@<服务器>
```

然后**新开终端**用密钥登录一次确认成功，再继续。服务器端权限要对，否则密钥会被拒：

```bash
chmod 700 ~/.ssh && chmod 600 ~/.ssh/authorized_keys
```

## 第三步：关闭密码与 root 直登

编辑 `/etc/ssh/sshd_config`（或在 `sshd_config.d/` 放一个自己的覆盖文件，注意加载顺序，靠前的文件优先）：

```
PasswordAuthentication no
KbdInteractiveAuthentication no
ChallengeResponseAuthentication no
PermitRootLogin prohibit-password
PubkeyAuthentication yes
```

**只关 `PasswordAuthentication` 不等于纯密钥登录**：键盘交互认证（`KbdInteractiveAuthentication`，旧名 `ChallengeResponseAuthentication`）走 PAM，同样能用密码登录，必须一并关闭。还要检查配置文件末尾的 `Match` 块——它可以对特定用户、组或来源 IP 覆盖全局设置，全局关了、Match 里开着，等于没关。

- `prohibit-password` 表示 root 只能用密钥、不能用密码；完全不用 root 登录的话设 `no`，日常用普通用户 + sudo
- 检查 `sshd_config.d/` 里有没有冲突项（如 cloud-init 的 `PasswordAuthentication yes`），有就改掉或删除
- 有些系统主配置文件被设了只读/不可变属性，改不动时先查 `lsattr /etc/ssh/sshd_config`

生效与验证：

```bash
sudo sshd -t && sudo systemctl reload ssh   # 部分发行版服务名是 sshd
sudo sshd -T | grep -E 'passwordauthentication|kbdinteractiveauthentication|permitrootlogin|pubkeyauthentication'
# 带用户/来源条件查生效值（Match 块只在匹配时才体现）
sudo sshd -T -C user=<用户>,host=<服务器>,addr=<来源IP> | grep -E 'passwordauthentication|kbdinteractiveauthentication'
```

验证清单（全部在**新开的会话**里做，旧会话保留到验证通过）：

1. 生效值：`passwordauthentication no` 且 `kbdinteractiveauthentication no`，带 `-C` 条件查询结果一致（Match 块没开后门）
2. 新会话密钥登录成功
3. 新会话密码方式被拒：`ssh -o PreferredAuthentications=password -o PubkeyAuthentication=no <用户>@<服务器>`
4. 新会话键盘交互方式被拒：`ssh -o PreferredAuthentications=keyboard-interactive -o PubkeyAuthentication=no <用户>@<服务器>`

四项全过才算完成。任一失败走回滚：恢复备份文件 → `sudo sshd -t` → reload → 用旧会话确认恢复，再报告用户排查，不要在半改状态下退出。

回滚步骤（改前就要准备好并告知用户）：

```bash
sudo cp /etc/ssh/sshd_config.bak-<日期> /etc/ssh/sshd_config
sudo sshd -t && sudo systemctl reload ssh
```

## 第四步：可选加强

- 装 fail2ban：反复失败自动封 IP，适合必须保留密码登录的场景
- 改 SSH 端口：只能减少扫描噪音，不算真正的安全措施，别当主要手段宣传
- 防火墙只放行自己的 IP 段：效果好但 IP 会变，锁死风险高，改前确保有控制台救援通道
- 保持系统更新：`sudo apt update && sudo apt upgrade`（升级前看一眼有没有要重启的内核）

## 报告格式

加固前：现状（密码登录开/关、24 小时失败次数、有无陌生成功登录）。
加固后：生效配置的实测输出、密钥登录验证结果、密码登录被拒验证结果、备份文件位置。

## 常见坑

- 关了密码登录才发现密钥没配好——顺序问题，见安全红线
- 改了主配置没生效：被 `sshd_config.d/` 的覆盖文件顶掉，或改完没 reload
- `systemctl restart ssh` 和 reload 的区别：reload 不断现有连接，优先 reload
- 密钥文件权限太宽（644 的私钥、777 的 .ssh 目录）会被 SSH 直接拒绝
- 家目录权限被改成全局可写，`StrictModes` 会拒绝密钥登录
- 只关了 IPv4 的监听忘了 IPv6，爆破从 v6 继续进来
