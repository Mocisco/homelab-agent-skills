# 贡献指南 / Contributing

欢迎补充新技能、改进现有手册、报告错误。

## 新技能的要求

1. **来自真实经验**：写你实际运维中踩过的坑和验证过的步骤，不要抄官方文档凑数。
2. **结构统一**：`skills/<技能名>/SKILL.md`，包含 YAML frontmatter（`name`、`description` 且写清触发场景），正文至少包含：适用场景、安全要求、所需权限、适用系统、危险操作、审批步骤（后四项可合并为紧凑列表）、操作步骤、常见坑。每个技能必须自包含，Agent 可能只加载单个技能。提交前跑 `python3 scripts/validate.py` 和 `python3 tests/run_tests.py`。
3. **安全要求必填**：每个技能都要写清哪些操作是破坏性的、动手前要确认什么、怎么验证和回滚。
4. **完全通用化**：不包含任何真实 IP、域名、账号、邮箱、令牌、个人路径。示例一律用占位符（`<服务器>`、`app.example.com`）。
5. **命令可验证**：给出的命令应能在主流发行版（Debian/Ubuntu 优先）上直接运行；发行版差异要注明。

## 改进现有技能

- 修正错误命令、补充遗漏的坑、更新过时写法（如 nginx http2 语法变化）都欢迎。
- 改动安全要求部分请在 PR 描述里说明理由。

## 提交方式

Fork 后提 Pull Request，标题说明改了哪个技能、为什么。一次 PR 聚焦一件事。

---

Contributions are welcome: new skills, fixes, and improvements. New skills must come from real operational experience, follow the existing structure (frontmatter with trigger scenarios, safety rules, steps, common pitfalls), and contain no real IPs, domains, accounts, or tokens — use placeholders such as `<server>` and `app.example.com`.
