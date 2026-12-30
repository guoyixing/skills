# skills

个人通用 AI Agent Skills 仓库（`~/.agents/skills/`），所有 Skill 均已配置 `disable-model-invocation: true`，仅在主动选择或显式调用时激活。

## 已收录 Skills

| Skill | 中文名 | 用途 |
| --- | --- | --- |
| `grill-me` | 反问需求 | 写代码前连续追问边界与设计决策 |
| `in-your-own-words` | 复述目标 | 动手前让 AI 用大白话复述目标确认对齐 |
| `reframe` | 术语查找 | 提炼专家术语与跨领域类比并重写需求 |
| `architect` | 架构设计 | 写跨边界代码前先定类型、签名与模块边界 |
| `to-tickets` | 拆解任务 | 按垂直切片与阻塞依赖拆解任务卡并直接输出到对话 |
| `tdd` | 测试驱动 | 红-绿-重构测试驱动开发 |
| `diagnosing-bugs` | 复现bug | 先稳定复现变红再定位根因并加回归测试 |
| `swarm` | 并行运行 | 拆分独立子任务并发执行并汇总报告 |
| `interrogate` | 盲区爆破 | 多视角对抗压测改动或方案，仅保留运行实证问题 |
| `improve-codebase-architecture` | 架构重构 | 扫描存量代码库并生成 HTML 报告，深化浅模块 |
| `branch-refactor` | 分支重构 | 对当前分支全部增量代码执行行为等价的结构重构 |
| `retro` | 环境复盘 | 会话后复盘并改进工程环境与规则 |
| `unslop` | 讲人话 | 清理文档与回复中的 AI 套话与废话 |
| `correct` | 防错固化 | 把重复犯的错固化成架构、类型、Lint 或测试 |
| `reflect` | 迭代SKILL | 复盘当前对话经验并更新到对应 Skill |
| `writing-for-agents` | AI文档规范 | 编写 `SKILL.md`、`AGENTS.md` 等 Agent 文档的规范 |

## 在其他电脑同步（方式 A）

如果新电脑的 `~/.agents/skills/` 已经存在（例如装过 Orca，里面已有自带技能）：

```bash
cd ~/.agents/skills
git init -b main
git remote add origin https://github.com/guoyixing/skills.git
git fetch origin
git checkout -b main origin/main --force || git pull origin main
```

如果是全新空目录：

```bash
git clone https://github.com/guoyixing/skills.git ~/.agents/skills
```

日常更新：

```bash
cd ~/.agents/skills
git pull          # 拉取最新
git add . && git commit -m "chore(skills): 更新技能" && git push   # 推送修改
```
