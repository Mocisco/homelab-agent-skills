---
name: nginx-reverse-proxy
description: 给自托管服务加 nginx 反向代理站点。当用户说"把这个服务挂到域名上""加个反代""配 HTTPS/证书"，或新服务部署完需要对外访问、websocket 连不上、反代 502 时使用。覆盖证书、http2、websocket、配置测试与回滚。
---

# nginx 反向代理新站点

## 适用场景

- 新部署的 Web 服务要通过域名 + HTTPS 访问
- 已有站点加子域名、换后端端口
- 反代后 websocket 断开、上传大文件失败、502 排查

## 安全要求

- 改配置前备份现有配置目录；新站点用独立文件（`sites-available/` + 软链到 `sites-enabled/`，或 `conf.d/` 下单独文件），不要往一个大文件里堆。
- **每次改完先 `sudo nginx -t`，通过才 reload**；测试失败绝不 reload，线上配置保持原样。
- reload 用 `sudo systemctl reload nginx`（不断现有连接），不要 restart。
- 后端服务如果只给自己用，绑 `127.0.0.1` 而不是 `0.0.0.0`，避免绕过反代和鉴权直连端口。改绑定前确认没有其他东西在直连这个端口。
- 管理后台类服务加一层鉴权（Basic Auth、IP 白名单或应用自带登录），不要裸奔上公网。

## 权限、系统、风险与审批

- **所需权限**：sudo（写站点配置、申请证书、reload nginx）；域名 DNS 修改权限；改后端绑定地址时需后端配置权限。
- **适用系统**：Linux（Debian/Ubuntu 优先）+ nginx 1.18+（http2 写法随版本不同）+ certbot 或等价 ACME 客户端。其他发行版目录布局可能不同，原则一致。
- **危险操作**：reload 错误配置（全部站点可能不可用，必须先 `nginx -t`）；把管理后台/无鉴权服务暴露公网；后端绑 0.0.0.0 绕过反代鉴权；改已有站点 server_name/证书路径；删站点软链/配置文件。
- **审批步骤**：① 新增站点说明域名、后端端口、是否加鉴权，确认后实施。② 修改/下线已有站点先说明影响域名与预计中断，确认后改，改前备份。③ reload 前 `nginx -t` 必须通过，验证通过才报告完成。④ 出问题先按回滚恢复服务，再排查。

## 标准站点模板

```nginx
server {
    listen 443 ssl;
    http2 on;                      # nginx 1.25+ 写法；旧版用 listen 443 ssl http2;
    server_name app.example.com;

    ssl_certificate     /etc/letsencrypt/live/app.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/app.example.com/privkey.pem;

    client_max_body_size 100m;     # 按服务需要调，网盘类要更大

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        # websocket 支持（聊天、终端、实时推送类服务必需）
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";

        proxy_read_timeout 300s;   # 长连接/大文件下载按需调
    }
}

server {
    listen 80;
    server_name app.example.com;
    return 301 https://$host$request_uri;
}
```

## 操作步骤

1. **确认后端活着**：`curl -sI http://127.0.0.1:<端口>/`，后端不通先修后端，不要在反代层猜
2. **DNS 先行**：域名 A/AAAA 记录指向服务器，等解析生效（`dig +short app.example.com`）再申请证书
3. **申请证书**：`sudo certbot certonly --nginx -d app.example.com`（或用 DNS 验证）；确认自动续期在跑：`systemctl status certbot.timer`，并 `sudo certbot renew --dry-run` 验证一次
4. **写站点配置**（模板见上），软链启用
5. **测试并 reload**：`sudo nginx -t && sudo systemctl reload nginx`
6. **验证**：`curl -sI https://app.example.com/` 看状态码和证书；浏览器实际打开看页面和登录；有 websocket 的服务实际用一下实时功能
7. **报告**：域名、后端端口、证书到期日、验证结果

## 回滚

新配置导致问题：删掉新站点的软链 → `nginx -t` → reload，立刻恢复原状。所以新站点独立成文件很重要，回滚就是删一个软链的事。改已有站点时先复制一份 `.bak`，出问题覆盖回去再 reload。

## 常见问题排查

| 现象 | 先查 |
|---|---|
| 502 Bad Gateway | 后端没起来/端口写错：`curl 127.0.0.1:<端口>`，看 `error.log` |
| 413 Request Entity Too Large | `client_max_body_size` 太小 |
| websocket 秒断 | 缺 Upgrade 头，或 `proxy_read_timeout` 太短 |
| 页面样式全丢、跳回 http | 后端不知道自己在 https 后面，检查 X-Forwarded-Proto 和应用的外部 URL 设置 |
| 证书过期 | certbot 自动续期没跑或 80 端口被占；手动 `certbot renew` 看报错 |
| 改了配置没生效 | 改的是 sites-available 但软链没建，或 reload 前 nginx -t 失败了没注意 |

## 常见坑

- 后端绑 0.0.0.0 又没鉴权，别人绕过域名直接 IP:端口就能进——反代的鉴权形同虚设
- 证书只申请了主域名，子域名访问报证书不匹配：申请时把要用的域名都带上，或用泛域名证书
- http2 写法随 nginx 版本不同，`nginx -t` 报 unknown directive 时换旧写法
- 上传/下载大文件超时：`proxy_read_timeout` 和 `client_max_body_size` 要一起调
- 在反代里加了 Basic Auth，但应用自己的 API/移动端不带凭据，功能全挂——加鉴权前想清楚谁在访问

## Risk（风险）

错误配置 reload 可能让全部站点不可用；后端绑 0.0.0.0 或管理后台无鉴权上公网会绕过反代保护。

## Approval（审批）

新增站点说明域名/后端端口/鉴权方式后实施；改已有站点先说明影响域名与中断，改前备份配置。

## Rollback（回滚）

删新站点软链后 `nginx -t` + reload 即恢复原状；改已有站点用 .bak 覆盖回去再 reload。
