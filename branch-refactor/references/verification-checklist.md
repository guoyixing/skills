# 检查机制与可观测等价核对规范

本文档定义 `branch-refactor` 的**三道硬门禁检查机制**与**交付核对表标准**，确保重构既严格受限于当前分支，又在行为与并发语义上 100% 可观测等价。

---

## 检查机制总览（三道门禁）

| 门禁 | 触发时机 | 检什么 | 不通过时动作 |
|---|---|---|---|
| **Gate 1：范围快照与不变量建账** | Phase 1 结束、构思方案前 | 明确基线 `merge-base`，锁定全量分支改动文件（含未提交与未跟踪），提取不可变契约与锁边界台账 | 补齐快照或向用户确认基线，禁止凭猜测开始设计 |
| **Gate 2：方案确认门禁** | Phase 2 结束、动笔改代码前 | 输出涉及文件、模块拆分边界、各深模块单一职责与红线清单，获得用户明确批准 | 停止等待用户确认，严禁提前修改业务代码 |
| **Gate 3：边界与等价终审** | Phase 4 实施完成后、交付前 | 机械比对 diff 边界（0 越界老文件）+ 结构卫生扫描 + 8 维可观测等价逐项举证 | 修复越界或等价偏差，重新运行校验直至全部通过 |

---

## Gate 1：范围锁定命令（任选脚本或纯 Git）

### 方式 A：使用内置审计脚本（推荐，跨平台，快照写入系统临时目录不污染仓库）

```bash
# 指定基线分支（例如 main / develop / origin/release）
python "<skill_dir>/scripts/scope_audit.py" snapshot --base <base-ref>

# 若省略 --base，脚本自动探测 origin/HEAD / main / master / develop
python "<skill_dir>/scripts/scope_audit.py" snapshot
```

记录脚本输出的 `Snapshot saved to: <snapshot-json-path>`，供 Gate 3 比对。

### 方式 B：纯 Git 命令采集

**PowerShell / Bash 通用**：
```bash
git rev-parse --abbrev-ref HEAD
git merge-base <base-ref> HEAD
# 1. 本分支已提交改动
git -c core.quotepath=false diff --name-status <merge-base>..HEAD
# 2. 暂存区改动
git -c core.quotepath=false diff --cached --name-status
# 3. 工作区未暂存改动
git -c core.quotepath=false diff --name-status
# 4. 未跟踪新增文件
git -c core.quotepath=false ls-files --others --exclude-standard
```

### Invariant Ledger（不变量台账）必填项

在读完上述全部文件后，在工作笔记或方案中逐项记录：
1. **外部入口**：Controller 路由 / RPC / 公开 Service 方法签名与入出参类型。
2. **异常与文案**：每个抛错分支的异常全限定名、错误码及**逐字错误文案**（注明哪些属于老类原有异常包导入，不可改动）。
3. **查询与权限**：全部 SQL ID / Mapper / Repository 调用、批查分片上限、绕过租户/组织权限的查询入口。
4. **锁与事务边界**：无状态校验点、悲观锁/编辑锁查询（如 `*ForUpdate`）、锁后重读与状态复检（TOCTOU 防护）的顺序、`@Transactional` 属性。
5. **策略分支**：哪些校验是 Fail-Fast、哪些是 Notification Pattern；哪些业务场景口径必须保持隔离（如全量 / Delta / 放行）。

---

## Gate 2：简明重构方案必含清单

提交给用户审批的方案必须覆盖以下 4 项，缺一不可：

- [ ] **涉及文件清单**：区分「本分支内重构文件」「拟新建深模块文件」「拟删除冗余文件」「明确不碰的历史老类」。
- [ ] **模块/类拆分边界与单一职责**：每个新类/核心协作者仅 1 项内聚职责，并说明它为何通过 Deletion Test（绝非 3~5 行透传胶水）。
- [ ] **值对象、网关与策略隔离方案**：说明消除了哪些重复与拼键、如何收口查询与分片、如何显式隔离多套校验模式与口径。
- [ ] **红线保护说明**：明确保证接口契约、逐字错误文案、老类异常导入、SQL 语义与锁顺序零变化。

> **阻断规则**：用户回复确认前，禁止调用任何写文件或编辑代码工具修改业务源码。

---

## Gate 3：重构后机械审计与八维等价核对

### 第一步：运行边界与结构卫生脚本

```bash
python "<skill_dir>/scripts/scope_audit.py" verify --snapshot "<snapshot-json-path>"
```

审阅输出：
- **`OUT_OF_SCOPE_VIOLATION` 必须为 0**：任何未在 Phase 1 快照中、但在 `merge-base` 已存在的历史文件若被修改，必须立刻回退（`git checkout -- <file>`），除非已在 Phase 2 获得用户明确特批。
- **`NEW_EXTRACTED_FILE` 逐一核对**：每个新文件必须与 Phase 2 批准的深模块清单完全一致，且通过 Deletion Test。
- **`HYGIENE` 告警逐条核销**：脚本自动扫描本分支新增/修改行中的过程讨论编号注释、字段注入、多余 `protected` 方法、手工拼键字符串及疑似 Shallow Class，逐条修复或给出明确合理化说明。

### 第二步：静态与编译检查（遵守项目本地约束）

- **默认情形**：运行项目类型检查 / 编译 / 与本分支直接相关的已有测试，或调用 IDE 静态问题扫描（如 `get_file_problems` / `lint_files` / `build_project`），确认 0 编译错误与 0 新增高危告警。
- **受限情形**：若当前工作区规则明确禁止运行构建命令或编写/运行单元测试，严禁违规执行，改用 IDE 静态诊断 + 人工逐行核对导入、泛型、签名与调用方，并在交付核对表中明确标注“按工作区约束未执行构建/测试，已通过静态诊断与人工核对”。

### 第三步：八维可观测等价逐项核对

逐项对照 Phase 1 的 **Invariant Ledger**，不得跳过任意一行：

1. **Diff 边界**：`git status` 与 `git diff --stat <merge-base>` 仅包含 Phase 2 批准文件，无无关老文件格式化或顺手改动。
2. **公开接口与契约**：路由、HTTP 方法、方法名、参数顺序与注解、DTO 字段名与空值语义 100% 不变。
3. **异常类型与逐字文案**：所有报错分支抛出的异常类（含包名）、错误码与**逐字错误文案**逐字符一致；新增类统一现代异常规范，既有老类原有异常包导入未改动。
4. **校验模式与策略隔离**：写操作保持 Fail-Fast（命中首错即抛，无多余查库）；批量/发布校验保持 Notification Pattern（全量收集 → 批量翻译 → 去重 → 单次抛出）；各业务场景口径（全量 / Delta / 放行）清晰分离未误合并。
5. **数据访问与权限语义**：SQL ID、查询参数、数据库 `IN` 分片上限与空集合短路行为等价；查询方法强类型且具备非空前置校验；绕过组织/租户权限的查询已显式命名并标注边界。
6. **并发与锁边界**：无状态参数校验仍在加锁前；加锁查询与锁后 **Lock-Then-Re-Read（TOCTOU 防护）** 相对顺序未重排、未合并、未跨锁提升；事务边界属性未变。
7. **深模块、值对象与可见性**：无父类无意义继承与字段注入残留；无 3~5 行透传 Shallow Module；长参数与 `#`/`\0` 拼键已替换为不可变值对象/参数对象；无继承关系的 `protected` 已收敛为 `private` 或 package-private。
8. **高信噪比与静态状态**：复述代码的废话注释已清理；`Q01` 等过程讨论编号已改写为自解释领域不变量说明（Why）；静态检查/编译通过。

---

## 交付模板：《可观测等价与 Diff 边界逐项核对表》

Phase 4 交付时直接套用下表，**每项必须填写具体的文件/符号/行号或命令输出作为证据**，禁止只写“已确认一致”：

```markdown
## 可观测等价与 Diff 边界核对表

### 1. Diff 边界审计
- 基线参考：`<base-ref>`（merge-base: `<short-sha>`）
- 越界修改老文件数：`0`（审计方式：`scope_audit.py verify` / `git diff --stat <merge-base>`）
- 文件变更总览：
  - 原分支内重构：`<file1>`, `<file2>`
  - 新拆深模块：`<new_file1>`（职责简述）, `<new_file2>`（职责简述）
  - 明确未动老类：`<legacy_file>`（原因简述）

### 2. 可观测等价逐项核对

| 核对维度 | 重构前位置 / 行为 | 重构后位置 / 行为 | 结论 | 验证依据 |
|---|---|---|---|---|
| 公开入口与入出参 | `ClassA#method(args)` | `ClassA#method(args)`（签名/路径不变） | 等价 | 对比方法签名与 DTO 字段无变更 |
| 异常类型与逐字文案 | 新增类 / 老类异常与文案清单 | 对应行号与逐字文案 | 等价 | 逐条比对文案字面量与异常包导入 |
| 校验模式（Fail-Fast vs Notification） | 写路径首错即抛；发布路径全量收集翻译去重 | 分别收口于写主干与 `*PublishValidator` | 等价 | 核对控制流与抛错时机未合并 |
| 多场景策略口径 | create 全量 / update Delta / publish 放行禁选 | 三个显式隔离策略方法 | 等价 | 逐分支核对过滤与拦截条件 |
| 数据访问、分片与权限边界 | 原散落命名 SQL、分片与越权查询 | 收口至 `*Gateway` 强类型方法 + 显式命名 | 等价 | 核对 SQL ID、分片常量与绕权参数完全一致 |
| 并发与锁边界（TOCTOU） | 锁前校验 → `forUpdate` → 锁后重读 | 保持同一先后顺序，无跨锁合并 | 等价 | 核对调用顺序与事务注解边界 |
| 模块深度、值对象与可见性 | 父类继承 / `@Autowired` / 拼键 / `protected` | 构造器 DI / 深模块 / 不可变值对象 / `private` | 达标 | 通过 Deletion Test；卫生扫描 0 阻断 |
| 注释信噪比与静态校验 | 含废话注释与过程编号 | 改写为领域不变量（Why）；静态校验状态 | 达标 | 卫生扫描结果 + IDE 诊断/构建输出 |
```
