---
name: branch-refactor
description: "【分支重构】对当前分支全部增量与修改代码（含未提交改动）执行可观测等价的结构重构：先锁范围并确认方案，再按深模块、单一抽象层次、值对象与策略隔离重构，最后逐项核对行为等价与 diff 边界。"
disable-model-invocation: true
---

# Branch-Scoped Behavior-Preserving Structural Refactoring

对当前分支相对基线的**全部增量与修改代码（含已提交、暂存区、工作区未提交及未跟踪新增文件）**执行一次**范围严格受控、对外行为可观测等价**的结构重构。

目标：不被动沿袭仓库既有老代码的坏味道，按目标语言/框架现代、克制、高信噪比的工程实践重新组织本分支代码，同时保证外部契约、查询语义与并发锁边界零漂移。

---

## 核心术语（Leading Words）

- **Scope Lock（范围锁定）**：仅限本分支相对基线分支的新增与修改文件，以及本分支内新拆出的协作者类；绝不波及分支外的无关老代码。
- **Invariant Ledger（不变量台账）**：动笔前从现有代码中提取的不可变行为清单（公开契约、异常类型与逐字文案、查询语义、锁边界、策略口径）。
- **Deep Module（深模块）**：用简单稳定的接口吞吐完整、内聚的业务或技术复杂度；必须通过 **Deletion Test**（若将其内联会扩散或复制真实复杂度，而非仅仅消掉一层透传包装）。
- **Stepdown & SLA（单一抽象层次与自顶向下）**：公开入口方法保持在同一抽象层次（一般 20~30 行），由前置卫语句拦截异常路径，文件内按 `公开入口 → 核心步骤 → 底层辅助` 顺序就近排版。
- **Policy Separation（策略隔离）**：语义不同的校验模式（如 Fail-Fast 与 Notification Pattern）及业务口径（如全量拦截、增量 Delta 校验、终态放行校验）显式隔离，禁止为去重而强行合并。
- **Observational Equivalence（可观测等价）**：重构前后接口路径、入出参结构、异常类型、逐字错误文案、查询语义、事务与锁先后顺序完全一致。

---

## 四阶段工作流与硬门禁

按顺序执行，**上一阶段未达到完成标准（Gate）前，禁止进入下一阶段**。

### Phase 1：定界与不变量建账（Scope Lock & Invariant Ledger）

1. 确定当前分支与基线分支（用户指定优先；未指定时按仓库默认主干或上游分支求 `git merge-base`；若基线不明确，先向用户确认）。
2. 锁定分支范围快照：运行 [scripts/scope_audit.py](scripts/scope_audit.py) 的 `snapshot` 命令（或按 [references/verification-checklist.md](references/verification-checklist.md) 中的 Git 命令手动采集），囊括：
   - 基线到 `HEAD` 的已提交改动；
   - 暂存区与工作区未提交修改；
   - 本分支未跟踪的新增源码文件。
3. 通读范围内全部增量与修改代码（以及被本分支直接引用的同类现代协作者范式），建立 **Invariant Ledger**：
   - 公开入口签名、路由/事件契约、入出参结构；
   - 异常类型、错误码、**逐字错误文案**（区分新增类统一规范与老类既有导入）；
   - 数据访问标识（SQL ID / Mapper / Repository 方法）、批处理分片阈值、显式绕过权限/租户范围的查询；
   - 并发与锁边界：无状态参数校验位置、悲观锁/编辑锁查询（如 `forUpdate`）、**Lock-Then-Re-Read（TOCTOU 防护）** 的先后顺序；
   - 需隔离的校验失败模式与多场景规则口径。

**Gate 1 完成标准**：已生成 Scope Lock 文件清单并完整列出 Invariant Ledger，未对未知基线或隐藏调用做猜测。

---

### Phase 2：简明重构方案与确认门禁（Plan-First Gate）

结合 [references/principles.md](references/principles.md) 的五大支柱与反模式清单，设计目标结构，并向用户提交一份**简明重构方案**，必须包含：

1. **涉及文件清单**：列出本分支待重构文件、拟新增的深模块文件、拟删除的冗余文件，以及明确声明「不改动」的既有老类。
2. **模块/类拆分边界与单一职责**：每个新增或重塑的模块用 1~2 句话说明它吞吐的完整复杂度，并确认无 Shallow Module（3~5 行透传胶水）。
3. **关键抽象与策略边界**：拟引入的值对象 / 参数对象 / 数据访问网关，以及显式保留隔离的校验模式与规则口径。
4. **不可变红线确认**：列出将在重构中严格保持不变的锁顺序、查询语义、异常包与错误文案。

> **硬门禁（Hard Gate）**：方案发出后**立即停止并等待用户明确确认**。获得确认前，禁止修改任何业务源代码。

---

### Phase 3：行为等价重构实施（Behavior-Preserving Execution）

用户确认方案后，严格在 Scope Lock 内按以下依赖顺序实施重构（参考 [examples/java-spring-before-after.md](examples/java-spring-before-after.md) 的完整 Before/After 范例）：

1. **下沉底层抽象**：先落地不可变值对象（Value Object）、参数对象（Parameter Object）与统一数据访问网关（Table Data Gateway / Repository Adapter），收口散落查询、数据库 `IN` 分片样板与带非空前置条件的强类型查询，显式命名并标注绕过权限范围的查询方法。
2. **重塑深模块与依赖关系**：对无意义的抽象父类与字段注入执行 Replace Subclass with Delegate + Constructor-Based DI，对齐仓库既有的现代协作者范式；显式隔离不同校验模式（Fail-Fast vs Notification Pattern）与不同场景业务口径。
3. **拉平主干与排版**：将公开入口重排为线性 Composed Method（单一抽象层次，一般 20~30 行），按 `无状态参数校验 → 获取数据/加锁 → 业务规则检查 → 状态变更/结果组装` 展开；用 Guard Clauses 压平嵌套，文件内严格按 Stepdown 顺序排版。
4. **收敛可见性与信噪比**：按 Least Visibility 将无继承覆写需求的 `protected` 收敛为 `private` 或同包可见；本分支新增类统一项目现代异常体系，不改动既有老类原有异常包导入；删除复述代码的废话注释，将过程讨论编号（如 `Q01` / 会议纪要编号）改写为自解释的领域不变量说明（只写 Why，不写 What）。

**静态校验遵守项目规则**：
- 若工作区无禁止构建/测试的规则，运行类型检查、编译或已有相关测试确认零回归；
- 若项目规则明确禁止执行构建或单元测试命令，改用 IDE 静态诊断/问题扫描与逐行类型核对，并在最终核对表中注明校验方式。

---

### Phase 4：可观测等价与 Diff 边界审计（Equivalence & Scope Audit）

严格按 [references/verification-checklist.md](references/verification-checklist.md) 执行终审：

1. 运行 [scripts/scope_audit.py](scripts/scope_audit.py) 的 `verify` 命令（对比 Phase 1 快照），确认零分支外越界修改，并逐条审阅脚本检出的结构卫生告警。
2. 对照 Phase 1 的 **Invariant Ledger** 逐项验证 8 个维度（Diff 边界、公开契约、异常与逐字文案、校验模式与策略隔离、查询与权限语义、并发与锁边界、模块深度与可见性、注释信噪比与静态检查）。
3. 向用户交付**《可观测等价与 Diff 边界逐项核对表》**：每一行必须给出具体的「重构前位置 → 重构后位置」及验证依据，禁止出现无证据的“已确认等价”。

**Gate 4 完成标准**：越界修改为 0，所有 Invariant Ledger 条目均有明确映射与证据，核对表完整交付。

---

## 五大结构支柱与三条红线（速查）

| 支柱 / 红线 | 核心要求 | 细则与样例 |
|---|---|---|
| 1. 线性主干与 SLA | 公开入口单一抽象层次（20~30 行）、Guard Clauses 压平嵌套、Stepdown 顺序消除跳读 | [principles.md §1](references/principles.md) |
| 2. 深模块与组合委托 | Replace Subclass with Delegate + 构造器注入；通过 Deletion Test，禁造 3~5 行透传 Shallow Module | [principles.md §2](references/principles.md) |
| 3. 值对象、网关与策略隔离 | 消除重复骨架与手工拼键；收口查询/分片到数据网关；隔离 Fail-Fast/Notification 及不同场景口径 | [principles.md §3](references/principles.md) |
| 4. 信息隐藏与高信噪比 | Least Visibility 收敛可见性；新增类统一规范且不动老类历史导入；注释只写领域不变量（Why） | [principles.md §4](references/principles.md) |
| 5. 红线：边界与等价 | 严守分支范围；接口/异常/逐字文案/SQL 语义零变化；锁前无状态校验与 Lock-Then-Re-Read 顺序零越界 | [principles.md §5](references/principles.md) |

---

## 按需延伸阅读

- **重构原则细节、反模式与跨语言映射**：读取 [references/principles.md](references/principles.md)
- **三道门禁、审计命令与交付核对表模板**：读取 [references/verification-checklist.md](references/verification-checklist.md)
- **完整 Before / After 代码、方案与核对表示例**：读取 [examples/java-spring-before-after.md](examples/java-spring-before-after.md)
- **范围快照与越界/卫生自动审计脚本**：执行 [scripts/scope_audit.py](scripts/scope_audit.py)
