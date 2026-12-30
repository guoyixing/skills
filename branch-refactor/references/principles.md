# 结构重构原则详述与反模式清单

本文档是 `branch-refactor` 的设计细则参考，用于 Phase 2 方案设计与 Phase 3 代码重塑。所有原则均强调**行为可观测等价**与**克制高信噪比**，禁止过度设计。

---

## 1. 线性主干与单一抽象层次（Composed Method + SLA + Guard Clauses）

### 目标形态
- **单一抽象层次（Single Level of Abstraction, SLA）**：公开入口方法只表达“做什么（业务步骤）”，不把参数判空循环、Map 分组、底层 SQL 拼装与主流程混写在一起；典型长度控制在 **20~30 行**（若业务本身简单且已极度清晰，不强拆）。
- **标准主干骨架**：
  ```text
  无状态参数校验（Guard Clauses）
    → 获取数据 / 加锁（Lock Acquisition & Re-Read）
    → 业务规则检查（Domain Policy Validation）
    → 状态变更与持久化（Mutation）
    → 结果组装与返回（Response Assembly）
  ```
- **Guard Clauses 压平嵌套**：尽早处理空值、非法参数、空集合与幂等早退，避免 3 层以上 `if/else` 嵌套。
- **Stepdown 排版顺序**：同一文件内严格遵循 `公开入口 → 主干核心步骤 → 私有底层辅助 → 内部值对象/常量` 的自顶向下阅读流，让读者从上往下顺读即可看懂，无需反复上下跳转。

### 常见反模式
- **为了凑 20 行把顺序逻辑硬切成 `step1()`/`step2()`/`step3()`**：拆分单元必须具有清晰的领域语义，而非机械按行切块。
- **把有状态校验（依赖查库）与无状态校验混在一起**：容易破坏锁前/锁后边界。

---

## 2. 深模块与组合委托（Deep Modules + Replace Subclass with Delegate + Constructor-Based DI）

### 目标形态
- **Replace Subclass with Delegate**：当本分支新增或改造的服务类继承了一个承担杂项工具/公共字段注入的抽象父类时，移除无意义的继承，改为组合职责单一的协作者。
- **构造器注入（Constructor-Based DI）**：用 `private final` 字段 + 构造器注入替代 `@Autowired` / `@Resource` 字段注入，使依赖显式、不可变、易测试，并主动对齐同仓库中已存在的现代协作者范式。
- **Deep Module 原则与 Deletion Test**：
  - 每个新抽出的类或方法都必须**吞吐完整、内聚的业务或技术复杂度**（例如：完整的发布校验引擎、统一的数据访问与分片网关）。
  - **Deletion Test**：问自己“如果删掉这个类/方法并内联到调用处，真实复杂度是被扩散/复制了，还是仅仅少了 3~5 行透传胶水？”
    - 复杂度扩散/复制 → **Deep Module，保留**。
    - 仅仅少了薄包装 → **Shallow Module，禁止拆分**。

### 常见反模式
- **贫血透传层**：新增 `XxxHelper` / `XxxManager` 只有几个 3~5 行直接转发给 DAO 的方法。
- **跨边界改造老父类**：试图修改整个仓库多个历史模块共同继承的抽象父类（违反 Scope Lock，极易引发分支外回归）。正确做法是在本分支类中脱离继承、改用委托，保持老父类不动。

---

## 3. 领域值对象、数据访问网关与策略隔离（Value Object + Table Data Gateway + Policy Separation）

### 3.1 消除结构重复与数据访问网关（Table Data Gateway）
- **合并真正同构的重复**：抽离 `create`/`update` 公共骨架、对称双端处理（如 `source`/`target`、`trigger`/`target`）中语义完全一致的逻辑。
- **收口数据访问样板**：将散落在多处的命名 SQL / Mapper 调用、数据库方言限制（如 Oracle `IN` 子句 900/1000 分片批查）、空集合短路等技术细节统一收口到专注的 **Table Data Gateway / Repository Adapter**。
- **强类型查询与前置条件**：将模糊的多用途查询（靠多个可空参数拼条件）拆分为按业务维度区分、带明确非空前置校验的强类型方法（例如区分 `findByParentId(parentId)` 与 `findByRuleId(ruleId)`）。
- **显式标注特权/越权查询**：任何绕过组织隔离、租户过滤或数据权限拦截的底层查询，必须在网关方法名中显式体现（如 `findAll...BypassingOrgScope` / `...Unscoped`），并用简短注释写明为何必须绕过及调用约束。

### 3.2 不可变值对象与参数对象（Value Object + Introduce Parameter Object）
- 当方法参数膨胀（例如超过 4~5 个，或频繁成组传递同一组业务字段）时，引入不可变的 **Parameter Object** 或 **Value Object**。
- 严禁用 `"#"`、`"\0"`、`":"`、`"|"` 等手工分隔符拼接字符串作为 Map 键或去重键：改为不可变内部值对象（如 Java `record` / `final class` 覆写 `equals`/`hashCode`，或目标语言的等效值类型），避免分隔符冲突与隐式顺序耦合。

### 3.3 策略隔离（Policy Separation — 反对过度 DRY）
这是行为等价重构中最容易踩坑的一点：**形似而神异的规则绝不可强行合并**。必须显式保留并隔离两类正交维度：

1. **错误报告模式隔离**：
   - **Fail-Fast（快速失败）**：常见于写操作（create/update），命中首条违规立即抛出异常，不做多余查询。
   - **Notification Pattern（全量收集模式）**：常见于发布前/提交前校验，需收集所有违规项 → 批量翻译名称/编码 → 去重 → 合并为一次异常抛出。
2. **生命周期业务口径隔离**：
   - 例如：新建场景（全量拦截禁用项）、更新场景（仅对本次变更部分做 **Delta Validation**，放行历史存量）、发布场景（放行已禁用项但强制要求目标处于已上架/生效态）。
   - 即使底层数据加载可复用，**策略判定方法与策略枚举/入口必须清晰分离**，让任何阅读者一眼看出各场景口径差异，防止后续维护误伤。

---

## 4. 信息隐藏与高信噪比（Least Visibility + Signal-to-Noise Ratio）

- **Least Visibility（最小可见性）**：
  - 将所有无子类覆写需求的 `protected` 方法收敛为 `private`（仅同包协作者需要时使用 package-private / internal）。
  - 内部辅助值对象若仅服务于单一类或单一包，保持 `private static` 或包内可见，不污染公共 API 命名空间。
- **异常与契约导入边界**：
  - 本分支**新增类**统一使用项目当前推荐的规范异常类型与公共契约；
  - 本分支**仅局部修改的既有老类**，保留其原有的异常包导入与外部签名风格，避免无故改变已有调用方捕获的异常类型或制造无关 diff。
- **注释信噪比（只写 Why，不写 What）**：
  - 删除复述代码的废话注释（如 `// 遍历列表`、`// 判空`、`// 调用查询`）。
  - 将需求/评审/对话过程中的临时编号（如 `Q01`、`Q03`、`评审意见2`、`讨论结论`）全部重写为**脱离上下文仍自解释的领域不变量说明**（说明为什么必须这样约束、防什么边界条件或并发隐患）。

---

## 5. 红线约束（Observational Equivalence & Concurrency Invariants）

1. **分支边界红线**：严禁顺手格式化、重命名或重构本分支未触及的历史老代码；若必须在既有老类中做最小适配（如注入新协作者），将 diff 控制在最小局部。
2. **可观测等价红线**：以下项在重构前后必须 **100% 等价**：
   - HTTP 路由 / RPC 签名 / 消息主题 / 方法公开签名；
   - 请求参数绑定与响应字段结构（含空值、集合空数组 vs `null` 语义、排序稳定性）；
   - 抛出异常的具体类（含包名）、错误码与**逐字错误文案**（包括标点、占位符与拼接顺序）；
   - 查询 ID、SQL 语义、分页/排序/过滤条件及权限边界。
3. **并发与锁边界红线**：
   - **锁前无状态校验**：纯参数/格式/非空校验留在获取数据库行锁或分布式锁之前，不拉长持锁时间。
   - **Lock-Then-Re-Read（TOCTOU 防护）**：加锁查询（如 `SELECT ... FOR UPDATE` / `findEditableForUpdate`）之后的重读与状态校验必须保持在锁后执行；**严禁**为“减少一次查询”把锁后重读提前到锁前，或将锁前预检与锁后重读合并。
   - **事务传播边界**：不改变 `@Transactional` 的传播级别、只读标记、回滚异常类型与代理自调用边界。

---

## 跨语言落地映射速查

核心思想与语言无关；在不同技术栈下对应落地为：

| 通用概念 | Java / Spring | TypeScript / Node | Python | Go |
|---|---|---|---|---|
| 组合委托 + 构造器 DI | `private final` + 构造器注入（移除 `@Autowired` 字段与冗余抽象父类） | 构造函数参数注入接口/协作者类（移除深继承） | `__init__` 显式注入协作者协议 (`Protocol`) | `struct` 持有小接口字段 + `NewXxx(...)` 构造 |
| 不可变值对象 | `record` 或 `private static final class`（覆写 `equals`/`hashCode`） | `readonly` 值类型 / 规范化 Key 构造器 | `@dataclass(frozen=True, slots=True)` | 不可变值 `struct`（天然可作 map key） |
| 数据访问网关 | `*Gateway` / `*RepositoryAdapter` 收口命名 SQL 与 `IN` 分片 | `*Repository` 封装 ORM / 批查分片 | `*Gateway` / `*Repo` 封装查询与分片 | `*Store` / `*Repo` 封装 SQL 与分片 |
| 最小可见性 | `private` / package-private（收敛无继承 `protected`） | 未导出模块私有函数 / `#private` | `_helper` 模块私有 + `__all__` | 小写未导出标识符 |
| 锁边界保护 | 锁前无状态校验 → `forUpdate` → 锁后重读 | 事务内 `FOR UPDATE` 后再读最新状态 | `with_for_update()` 后重读校验 | `SELECT ... FOR UPDATE` 在同一 `tx` 内先锁后读 |
