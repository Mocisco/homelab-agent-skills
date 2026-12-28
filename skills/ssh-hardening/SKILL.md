---
name: ssh-hardening
description: 自托管服务器 SSH 安全加固。当用户说"SSH 被爆破""关掉密码登录""服务器安全加固"，或新服务器上线、巡检发现大量登录失败时使用。覆盖密钥登录、关闭密码与 root 登录、爆破检查，强调改前备份、验证顺序与防锁死。
---

# SSH 安全加固

## 适用场景

- 新服务器上线后的第一件事
- 日志里大量登录失败、被扫端口爆破
- 密码登录还开着，想切到纯密钥

## 安全要求

- **顺序不能错**：先确认密钥登录能用 → 再关密码登录 → 最后验证。反过来做会把自己锁在门外，只能走服务商控制台救援。
- 改前确认救援入口可用：服务商控制台/VNC/带外访问能打开并能登录（实际打开确认，不要只确认账号存在）。没有可用救援入口时不要关密码登录。
- 改配置前备份**本次实际修改的全部文件**，包括 `sshd_config.d/` 下要改的文件（见审批步骤）；只备份主文件、回滚时漏掉覆盖文件，等于没回滚。
- 改完先 `sudo sshd -t` 测语法，通过了再 reload；reload 后**不要关当前会话**，另开独立新连接验证（禁用连接复用，见验证清单），确认无误才退出旧会话。
- 云厂商镜像常有覆盖配置（如 `/etc/ssh/sshd_config.d/` 下的 cloud-init 文件），主配置改了却被覆盖文件顶掉——改完必须用 `sudo sshd -T | grep -E 'passwordauthentication|permitrootlogin'` 看最终生效值，不要只看自己改的文件。
- 不要把私钥贴进聊天或提交到 Git；公钥可以公开。

## 权限、系统、风险与审批

- **所需权限**：服务器 sudo/root（改 sshd 配置、读认证日志、reload 服务）；客户端能生成密钥并保留一个已登录会话；服务商控制台/VNC 等带外救援通道。
- **适用系统**：Linux（Debian/Ubuntu 优先，服务名 ssh；RHEL 系为 sshd）+ OpenSSH 8+。云厂商镜像注意 `sshd_config.d/` 覆盖文件与 cloud-init 注入项。
- **危险操作**：关闭密码/键盘交互登录（密钥没配好会锁死）；改 `PermitRootLogin`、监听端口、防火墙放行范围；删除或覆盖 `authorized_keys`、改家目录/.ssh 权限；restart 而非 reload sshd。
- **审批步骤**（独立关卡，不可跳步）：① 改前计划确认：报告现状证据、拟改的每一项及涉及的全部配置文件、预计影响、回滚方法，用户明确同意后才改。② 确认救援入口实际可用。③ 备份全部拟改文件并记录路径。④ 保留当前已登录会话；验证只在独立新连接里做。⑤ 验证全部通过才报告完成；任一失败立即回滚并 reload，再报告。⑥ 关闭旧会话、删除备份等收尾在验证通过后进行。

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

验证清单（全部用**独立新连接**做，旧会话保留到验证通过）。注意：如果客户端配了连接复用（ControlMaster），新开的终端可能复用旧连接，测到的不是新认证。验证命令统一加 `-o ControlMaster=no -o ControlPath=none` 禁用复用：

1. 生效值：`passwordauthentication no` 且 `kbdinteractiveauthentication no`，带 `-C` 条件查询结果一致（Match 块没开后门）
2. 新连接密钥登录成功，且确实走的密钥认证：`ssh -v -o ControlMaster=no -o ControlPath=none -o PreferredAuthentications=publickey -o PasswordAuthentication=no <用户>@<服务器> true`，verbose 输出应出现 `Authentication succeeded (publickey)`；只看到登录成功不够，可能是复用旧连接或走了其他认证方式
3. 新连接密码方式被拒：`ssh -o ControlMaster=no -o ControlPath=none -o PreferredAuthentications=password -o PubkeyAuthentication=no <用户>@<服务器>`
4. 新连接键盘交互方式被拒：`ssh -o ControlMaster=no -o ControlPath=none -o PreferredAuthentications=keyboard-interactive -o PubkeyAuthentication=no <用户>@<服务器>`

四项全过才算完成。任一失败走回滚：恢复全部备份文件 → `sudo sshd -t` → reload → 用旧会话确认恢复，再报告用户排查，不要在半改状态下退出。

备份与回滚（改前准备好并告知用户）。备份覆盖本次实际修改的全部文件，例如同时改主配置和一个覆盖文件时：

```bash
STAMP=$(date +%Y%m%d-%H%M%S)
sudo cp -a /etc/ssh/sshd_config /etc/ssh/sshd_config.bak-$STAMP
sudo cp -a /etc/ssh/sshd_config.d/<覆盖文件>.conf /etc/ssh/sshd_config.d/<覆盖文件>.conf.bak-$STAMP
# 记录每个备份文件的完整路径；新建的覆盖文件没有原文件，回滚时删除它
# 备份名不要以 .conf 结尾，否则会被 sshd_config.d/*.conf 的 Include 误加载
```

回滚时逐个恢复上面记录的全部文件（新建的删除），再测试并 reload：

```bash
sudo cp -a /etc/ssh/sshd_config.bak-<时间戳> /etc/ssh/sshd_config
sudo cp -a /etc/ssh/sshd_config.d/<覆盖文件>.conf.bak-<时间戳> /etc/ssh/sshd_config.d/<覆盖文件>.conf
sudo sshd -t && sudo systemctl reload ssh
```

## 第四步：可选加强

- 装 fail2ban：反复失败自动封 IP，适合必须保留密码登录的场景
- 改 SSH 端口：只能减少扫描噪音，不算真正的安全措施，别当主要手段宣传
- 防火墙只放行自己的 IP 段：效果好但 IP 会变，锁死风险高，改前确保有控制台救援通道
- 保持系统更新：`sudo apt update && sudo apt upgrade`（升级前看一眼有没有要重启的内核）

## 报告格式

加固前：现状（密码登录开/关、24 小时失败次数、有无陌生成功登录）。
加固后：生效配置的实测输出、新连接密钥认证的 verbose 证据、密码与键盘交互被拒的验证结果、全部备份文件位置。

## 常见坑

- 关了密码登录才发现密钥没配好——顺序问题，见安全要求
- 改了主配置没生效：被 `sshd_config.d/` 的覆盖文件顶掉，或改完没 reload
- `systemctl restart ssh` 和 reload 的区别：reload 不断现有连接，优先 reload
- 密钥文件权限太宽（644 的私钥、777 的 .ssh 目录）会被 SSH 直接拒绝
- 家目录权限被改成全局可写，`StrictModes` 会拒绝密钥登录
- 只关了 IPv4 的监听忘了 IPv6，爆破从 v6 继续进来

## Risk（风险）

关密码登录前密钥没配好会把自己锁在门外，只能走服务商控制台救援；sshd_config.d 覆盖文件可能让主配置改动不生效或回滚不彻底。

## Approval（审批）

独立关卡不可跳步：计划与全部拟改文件经用户明确同意、救援入口实际验证可用、备份全部拟改文件后才改；保留已登录会话。

## Rollback（回滚）

任一验证失败立即用备份恢复全部文件（含新建的覆盖文件要删除），`sshd -t` 通过后 reload，用独立新连接复验。
