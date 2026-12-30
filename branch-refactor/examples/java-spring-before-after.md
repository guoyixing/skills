# 通用端到端样例（Java / Spring）：订单路由规则分支重构

本样例使用虚构的**订单路由规则（`OrderRoutingRule`）**领域，完整演示 `branch-refactor` 的四个阶段产出：
1. 重构前代码（集中体现本分支新增代码中常见的结构坏味道）；
2. Phase 2 简明重构方案示例；
3. 重构后代码（深模块、单一抽象层次、值对象、数据网关、策略隔离、锁边界保护）；
4. Phase 4 可观测等价与 Diff 边界核对表示例。

---

## 1. 重构前（Before）：典型增量代码坏味道

假设当前分支新增/修改了路由规则的新建、编辑与发布校验逻辑，同时沿袭了仓库老代码的写法：

```java
@Service
public class OrderRoutingRuleServiceImpl extends AbstractLegacyCrudService {

    @Autowired
    private NamedQueryDao namedQueryDao;

    @Autowired
    private WarehouseCatalogDao warehouseCatalogDao;

    @Autowired
    private RoutingPlanLockDao routingPlanLockDao;

    /**
     * 新建路由规则
     */
    @Transactional(rollbackFor = Exception.class)
    public Long createRule(RuleSaveCmd cmd) {
        // 判空
        if (cmd == null || cmd.getPlanId() == null) {
            throw new BusinessException("计划ID不能为空");
        }
        if (cmd.getSourceCatalogId() == null || cmd.getTargetCatalogId() == null) {
            throw new BusinessException("源目录与目标目录不能为空");
        }
        // 加锁（必须在无状态校验之后）
        RoutingPlan plan = routingPlanLockDao.findEditableForUpdate(cmd.getPlanId());
        if (plan == null) {
            throw new BusinessException("当前计划不可编辑");
        }
        // Q03: 锁后必须重读规则防止并发重复写入
        List<OrderRoutingRule> existing = namedQueryDao.queryList(
                "orderRoutingRule.queryRules",
                Map.of("planId", cmd.getPlanId(), "bypassOrg", true));
        // 校验源端与目标端（重复代码 + 手工拼键）
        Map<String, CatalogItem> catalogMap = loadCatalogMapWithChunk(
                List.of(cmd.getSourceCatalogId(), cmd.getTargetCatalogId()));
        CatalogItem src = catalogMap.get(cmd.getSourceCatalogId() + "#" + cmd.getSourceNodeCode());
        if (src == null || !src.isListed()) {
            throw new BusinessException("源节点未上架");
        }
        if (src.isDisabled()) {
            throw new BusinessException("源节点已禁选");
        }
        CatalogItem tgt = catalogMap.get(cmd.getTargetCatalogId() + "#" + cmd.getTargetNodeCode());
        if (tgt == null || !tgt.isListed()) {
            throw new BusinessException("目标节点未上架");
        }
        if (tgt.isDisabled()) {
            throw new BusinessException("目标节点已禁选");
        }
        checkDuplicate(existing, null, cmd.getPlanId(), cmd.getSourceCatalogId(), cmd.getSourceNodeCode(),
                cmd.getTargetCatalogId(), cmd.getTargetNodeCode(), cmd.getRuleType(), cmd.getPriority());
        OrderRoutingRule entity = buildEntity(cmd);
        namedQueryDao.insert("orderRoutingRule.insert", entity);
        return entity.getId();
    }

    /**
     * 更新路由规则（Q05: 仅对变更端点校验禁选，未改动的历史端点允许保留已禁选）
     */
    @Transactional(rollbackFor = Exception.class)
    public void updateRule(RuleSaveCmd cmd) {
        if (cmd == null || cmd.getRuleId() == null || cmd.getPlanId() == null) {
            throw new BusinessException("参数不完整");
        }
        RoutingPlan plan = routingPlanLockDao.findEditableForUpdate(cmd.getPlanId());
        if (plan == null) {
            throw new BusinessException("当前计划不可编辑");
        }
        List<OrderRoutingRule> existing = namedQueryDao.queryList(
                "orderRoutingRule.queryRules",
                Map.of("planId", cmd.getPlanId(), "bypassOrg", true));
        OrderRoutingRule current = existing.stream()
                .filter(r -> Objects.equals(r.getId(), cmd.getRuleId()))
                .findFirst()
                .orElseThrow(() -> new BusinessException("规则不存在"));
        // ... 再次手写 40 行与 create 几乎相同的加载与双端校验，仅在禁选处多判断“是否发生变更”
    }

    /**
     * 发布前全量校验（Q12: 放行已禁选节点，但必须全部已上架；需收集所有错误并批量翻译后单次抛出）
     */
    public void validateBeforePublish(Long planId) {
        List<OrderRoutingRule> rules = namedQueryDao.queryList(
                "orderRoutingRule.queryRules",
                Map.of("planId", planId, "bypassOrg", true));
        // ... 混在 Service 里做 60 行全量收集、900 分片查询、名称翻译与去重抛错
    }

    // 无子类覆写却标为 protected，且 9 参数 + 手工拼键
    protected void checkDuplicate(List<OrderRoutingRule> existing, Long excludeRuleId, Long planId,
                                  Long srcCatalogId, String srcNodeCode, Long tgtCatalogId,
                                  String tgtNodeCode, String ruleType, Integer priority) {
        // ...
    }

    // 散落多处的 Oracle 900 分片样板
    protected Map<String, CatalogItem> loadCatalogMapWithChunk(List<Long> ids) {
        Map<String, CatalogItem> result = new HashMap<>();
        for (int i = 0; i < ids.size(); i += 900) {
            List<Long> sub = ids.subList(i, Math.min(i + 900, ids.size()));
            for (CatalogItem item : warehouseCatalogDao.findByIds(sub)) {
                result.put(item.getCatalogId() + "#" + item.getNodeCode(), item);
            }
        }
        return result;
    }
}
```

---

## 2. Phase 2 简明重构方案示例（先确认、后动笔）

> **分支范围**：基线 `origin/main`（merge-base `a1b2c3d`），仅涉及本分支新增/修改的 2 个文件，明确不改动既有老类 `LegacyFlowEntryServiceImpl` 及其历史异常包导入。
>
> **文件与深模块拆分边界**：
> 1. `OrderRoutingRuleServiceImpl`（重构，保留公开入口签名）：移除 `AbstractLegacyCrudService` 继承与 `@Autowired` 字段注入，改为构造器注入；公开入口压平为 20~30 行线性主干（Stepdown 顺序）；写操作保持 **Fail-Fast**，显式隔离 `create`（全量禁选校验）与 `update`（仅校验变更端点的 **Delta Validation**）。
> 2. `OrderRoutingRulePublishValidator`（新增深模块，对齐同库既有 `*PublishValidator` 范式）：承载完整发布校验复杂度——**Notification Pattern** 全量收集违规、批量翻译节点名称、去重后单次抛出，显式执行 `publish` 口径（放行已禁选、仅校验已上架）。
> 3. `OrderRoutingRuleGateway`（新增深模块，Table Data Gateway）：统一收口命名 SQL ID、Oracle 900 分片查询、强类型非空前置校验查询（按 `planId`/`ruleId` 拆分），并显式命名 `findAllByPlanIdBypassingOrgScope` 标明绕过组织权限语义。
> 4. 不可变内部/包级值对象 `RuleEndpoint`、`CatalogTargetKey`：替代 9 参数签名与 `"#"` 手工拼键。
>
> **红线承诺**：不改变任何方法签名、异常类、逐字错误文案、SQL ID 与参数语义；严格保留 `无状态校验 → findEditableForUpdate → 锁后重读(TOCTOU)` 顺序。请确认是否按此方案实施？

---

## 3. 重构后（After）：现代、克制、高信噪比结构

### 3.1 统一数据访问网关（Table Data Gateway）

```java
@Component
class OrderRoutingRuleGateway {

    private static final int DB_IN_CLAUSE_BATCH_SIZE = 900;
    private static final String SQL_QUERY_RULES = "orderRoutingRule.queryRules";
    private static final String SQL_INSERT_RULE = "orderRoutingRule.insert";
    private static final String SQL_UPDATE_RULE = "orderRoutingRule.update";

    private final NamedQueryDao namedQueryDao;
    private final WarehouseCatalogDao warehouseCatalogDao;
    private final RoutingPlanLockDao routingPlanLockDao;

    OrderRoutingRuleGateway(NamedQueryDao namedQueryDao,
                            WarehouseCatalogDao warehouseCatalogDao,
                            RoutingPlanLockDao routingPlanLockDao) {
        this.namedQueryDao = namedQueryDao;
        this.warehouseCatalogDao = warehouseCatalogDao;
        this.routingPlanLockDao = routingPlanLockDao;
    }

    RoutingPlan lockEditablePlan(Long planId) {
        Objects.requireNonNull(planId, "planId must not be null");
        return routingPlanLockDao.findEditableForUpdate(planId);
    }

    /**
     * 绕过组织权限过滤读取计划下全量规则。
     * 领域不变量：跨组织共享计划的冲突检测与发布校验必须看到计划内所有规则，避免不同组织并发写入重复路由。
     */
    List<OrderRoutingRule> findAllByPlanIdBypassingOrgScope(Long planId) {
        Objects.requireNonNull(planId, "planId must not be null");
        return namedQueryDao.queryList(SQL_QUERY_RULES, Map.of("planId", planId, "bypassOrg", true));
    }

    Optional<OrderRoutingRule> findByRuleIdBypassingOrgScope(Long ruleId) {
        Objects.requireNonNull(ruleId, "ruleId must not be null");
        List<OrderRoutingRule> rows = namedQueryDao.queryList(
                SQL_QUERY_RULES, Map.of("ruleId", ruleId, "bypassOrg", true));
        return rows.stream().findFirst();
    }

    Map<CatalogTargetKey, CatalogItem> findCatalogItemsByKeys(Collection<CatalogTargetKey> keys) {
        if (keys == null || keys.isEmpty()) {
            return Collections.emptyMap();
        }
        List<Long> distinctCatalogIds = keys.stream()
                .map(CatalogTargetKey::catalogId)
                .distinct()
                .toList();

        Map<CatalogTargetKey, CatalogItem> index = new HashMap<>();
        for (int start = 0; start < distinctCatalogIds.size(); start += DB_IN_CLAUSE_BATCH_SIZE) {
            List<Long> batch = distinctCatalogIds.subList(
                    start, Math.min(start + DB_IN_CLAUSE_BATCH_SIZE, distinctCatalogIds.size()));
            for (CatalogItem item : warehouseCatalogDao.findByIds(batch)) {
                index.put(new CatalogTargetKey(item.getCatalogId(), item.getNodeCode()), item);
            }
        }
        return index;
    }

    void insert(OrderRoutingRule entity) {
        namedQueryDao.insert(SQL_INSERT_RULE, entity);
    }

    void update(OrderRoutingRule entity) {
        namedQueryDao.update(SQL_UPDATE_RULE, entity);
    }
}
```

### 3.2 不可变领域值对象（替代长参数与手工拼键）

```java
record CatalogTargetKey(Long catalogId, String nodeCode) {
    CatalogTargetKey {
        Objects.requireNonNull(catalogId, "catalogId must not be null");
        Objects.requireNonNull(nodeCode, "nodeCode must not be null");
    }
}

record RuleEndpoint(EndpointRole role, CatalogTargetKey targetKey) {
    enum EndpointRole {
        SOURCE("源节点"),
        TARGET("目标节点");

        private final String displayName;

        EndpointRole(String displayName) {
            this.displayName = displayName;
        }

        String displayName() {
            return displayName;
        }
    }
}

record RuleIdentity(Long planId, CatalogTargetKey source, CatalogTargetKey target, String ruleType) {
    boolean matches(OrderRoutingRule rule) {
        return Objects.equals(planId, rule.getPlanId())
                && Objects.equals(source, new CatalogTargetKey(rule.getSourceCatalogId(), rule.getSourceNodeCode()))
                && Objects.equals(target, new CatalogTargetKey(rule.getTargetCatalogId(), rule.getTargetNodeCode()))
                && Objects.equals(ruleType, rule.getRuleType());
    }
}
```

### 3.3 独立发布校验器（Deep Module + Notification Pattern + Publish 口径隔离）

```java
@Component
public class OrderRoutingRulePublishValidator {

    private final OrderRoutingRuleGateway gateway;

    public OrderRoutingRulePublishValidator(OrderRoutingRuleGateway gateway) {
        this.gateway = gateway;
    }

    /**
     * 发布前全量校验采用 Notification Pattern：收集全部违规并批量翻译名称后去重单次抛出。
     * 发布口径明确放行历史已禁选节点，仅强制要求源/目标节点均处于已上架状态。
     */
    public void validatePlanRules(Long planId) {
        if (planId == null) {
            throw new BusinessException("计划ID不能为空");
        }
        List<OrderRoutingRule> rules = gateway.findAllByPlanIdBypassingOrgScope(planId);
        if (rules.isEmpty()) {
            return;
        }

        List<CatalogTargetKey> allKeys = collectEndpointKeys(rules);
        Map<CatalogTargetKey, CatalogItem> catalogIndex = gateway.findCatalogItemsByKeys(allKeys);

        LinkedHashSet<String> errorMessages = collectUnlistedViolations(rules, catalogIndex);
        if (!errorMessages.isEmpty()) {
            throw new BusinessException(String.join("；", errorMessages));
        }
    }

    private List<CatalogTargetKey> collectEndpointKeys(List<OrderRoutingRule> rules) {
        List<CatalogTargetKey> keys = new ArrayList<>(rules.size() * 2);
        for (OrderRoutingRule rule : rules) {
            keys.add(new CatalogTargetKey(rule.getSourceCatalogId(), rule.getSourceNodeCode()));
            keys.add(new CatalogTargetKey(rule.getTargetCatalogId(), rule.getTargetNodeCode()));
        }
        return keys;
    }

    private LinkedHashSet<String> collectUnlistedViolations(List<OrderRoutingRule> rules,
                                                            Map<CatalogTargetKey, CatalogItem> catalogIndex) {
        LinkedHashSet<String> errors = new LinkedHashSet<>();
        for (OrderRoutingRule rule : rules) {
            checkPublishEndpoint(RuleEndpoint.EndpointRole.SOURCE,
                    new CatalogTargetKey(rule.getSourceCatalogId(), rule.getSourceNodeCode()),
                    catalogIndex, errors);
            checkPublishEndpoint(RuleEndpoint.EndpointRole.TARGET,
                    new CatalogTargetKey(rule.getTargetCatalogId(), rule.getTargetNodeCode()),
                    catalogIndex, errors);
        }
        return errors;
    }

    private void checkPublishEndpoint(RuleEndpoint.EndpointRole role,
                                      CatalogTargetKey key,
                                      Map<CatalogTargetKey, CatalogItem> catalogIndex,
                                      Set<String> errors) {
        CatalogItem item = catalogIndex.get(key);
        if (item == null || !item.isListed()) {
            String label = item != null ? item.getDisplayName() : key.nodeCode();
            errors.add(role.displayName() + "[" + label + "]未上架");
        }
        // 故意不校验 item.isDisabled()：已配置规则发布时允许沿用已禁选的历史节点
    }
}
```

### 3.4 写服务主干（Stepdown + Guard Clauses + Constructor DI + 锁边界与策略隔离）

```java
@Service
public class OrderRoutingRuleServiceImpl {

    private final OrderRoutingRuleGateway gateway;
    private final OrderRoutingRulePublishValidator publishValidator;

    public OrderRoutingRuleServiceImpl(OrderRoutingRuleGateway gateway,
                                       OrderRoutingRulePublishValidator publishValidator) {
        this.gateway = gateway;
        this.publishValidator = publishValidator;
    }

    @Transactional(rollbackFor = Exception.class)
    public Long createRule(RuleSaveCmd cmd) {
        requireStatelessCreateParams(cmd);

        // 严格保持锁边界：无状态校验在锁前，行锁获取后再重读规则集合防护 TOCTOU
        requireEditablePlanLock(cmd.getPlanId());
        List<OrderRoutingRule> existingRules = gateway.findAllByPlanIdBypassingOrgScope(cmd.getPlanId());

        List<RuleEndpoint> endpoints = extractEndpoints(cmd);
        validateEndpointsOnCreateFailFast(endpoints);
        requireNoDuplicateRule(existingRules, null, buildIdentity(cmd));

        OrderRoutingRule entity = buildNewEntity(cmd);
        gateway.insert(entity);
        return entity.getId();
    }

    @Transactional(rollbackFor = Exception.class)
    public void updateRule(RuleSaveCmd cmd) {
        requireStatelessUpdateParams(cmd);

        requireEditablePlanLock(cmd.getPlanId());
        List<OrderRoutingRule> existingRules = gateway.findAllByPlanIdBypassingOrgScope(cmd.getPlanId());
        OrderRoutingRule current = findRequiredRule(existingRules, cmd.getRuleId());

        validateEndpointsOnUpdateDeltaFailFast(current, extractEndpoints(cmd));
        requireNoDuplicateRule(existingRules, cmd.getRuleId(), buildIdentity(cmd));

        applyChanges(current, cmd);
        gateway.update(current);
    }

    public void validateBeforePublish(Long planId) {
        publishValidator.validatePlanRules(planId);
    }

    // ---- 核心步骤（Stepdown 顺序，全 private） ----

    private void requireStatelessCreateParams(RuleSaveCmd cmd) {
        if (cmd == null || cmd.getPlanId() == null) {
            throw new BusinessException("计划ID不能为空");
        }
        if (cmd.getSourceCatalogId() == null || cmd.getTargetCatalogId() == null) {
            throw new BusinessException("源目录与目标目录不能为空");
        }
    }

    private void requireStatelessUpdateParams(RuleSaveCmd cmd) {
        if (cmd == null || cmd.getRuleId() == null || cmd.getPlanId() == null) {
            throw new BusinessException("参数不完整");
        }
    }

    private void requireEditablePlanLock(Long planId) {
        if (gateway.lockEditablePlan(planId) == null) {
            throw new BusinessException("当前计划不可编辑");
        }
    }

    /** 新建口径（Fail-Fast）：源/目标双端均强制要求已上架且未禁选。 */
    private void validateEndpointsOnCreateFailFast(List<RuleEndpoint> endpoints) {
        Map<CatalogTargetKey, CatalogItem> catalogIndex = loadCatalogIndex(endpoints);
        for (RuleEndpoint endpoint : endpoints) {
            CatalogItem item = requireListedEndpoint(endpoint, catalogIndex);
            if (item.isDisabled()) {
                throw new BusinessException(endpoint.role().displayName() + "已禁选");
            }
        }
    }

    /** 更新口径（Fail-Fast + Delta Validation）：两端均验已上架，仅对本次发生变更的端点拦截已禁选。 */
    private void validateEndpointsOnUpdateDeltaFailFast(OrderRoutingRule current, List<RuleEndpoint> endpoints) {
        Map<CatalogTargetKey, CatalogItem> catalogIndex = loadCatalogIndex(endpoints);
        for (RuleEndpoint endpoint : endpoints) {
            CatalogItem item = requireListedEndpoint(endpoint, catalogIndex);
            if (isEndpointChanged(current, endpoint) && item.isDisabled()) {
                throw new BusinessException(endpoint.role().displayName() + "已禁选");
            }
        }
    }

    private void requireNoDuplicateRule(List<OrderRoutingRule> existingRules,
                                        Long excludeRuleId,
                                        RuleIdentity candidate) {
        boolean duplicated = existingRules.stream()
                .filter(rule -> !Objects.equals(rule.getId(), excludeRuleId))
                .anyMatch(candidate::matches);
        if (duplicated) {
            throw new BusinessException("已存在相同路由规则");
        }
    }

    // ---- 底层辅助 ----

    private CatalogItem requireListedEndpoint(RuleEndpoint endpoint,
                                              Map<CatalogTargetKey, CatalogItem> catalogIndex) {
        CatalogItem item = catalogIndex.get(endpoint.targetKey());
        if (item == null || !item.isListed()) {
            throw new BusinessException(endpoint.role().displayName() + "未上架");
        }
        return item;
    }

    private Map<CatalogTargetKey, CatalogItem> loadCatalogIndex(List<RuleEndpoint> endpoints) {
        List<CatalogTargetKey> keys = endpoints.stream().map(RuleEndpoint::targetKey).toList();
        return gateway.findCatalogItemsByKeys(keys);
    }

    private boolean isEndpointChanged(OrderRoutingRule current, RuleEndpoint endpoint) {
        CatalogTargetKey previous = endpoint.role() == RuleEndpoint.EndpointRole.SOURCE
                ? new CatalogTargetKey(current.getSourceCatalogId(), current.getSourceNodeCode())
                : new CatalogTargetKey(current.getTargetCatalogId(), current.getTargetNodeCode());
        return !Objects.equals(previous, endpoint.targetKey());
    }

    private List<RuleEndpoint> extractEndpoints(RuleSaveCmd cmd) {
        return List.of(
                new RuleEndpoint(RuleEndpoint.EndpointRole.SOURCE,
                        new CatalogTargetKey(cmd.getSourceCatalogId(), cmd.getSourceNodeCode())),
                new RuleEndpoint(RuleEndpoint.EndpointRole.TARGET,
                        new CatalogTargetKey(cmd.getTargetCatalogId(), cmd.getTargetNodeCode())));
    }

    private RuleIdentity buildIdentity(RuleSaveCmd cmd) {
        return new RuleIdentity(
                cmd.getPlanId(),
                new CatalogTargetKey(cmd.getSourceCatalogId(), cmd.getSourceNodeCode()),
                new CatalogTargetKey(cmd.getTargetCatalogId(), cmd.getTargetNodeCode()),
                cmd.getRuleType());
    }

    private OrderRoutingRule findRequiredRule(List<OrderRoutingRule> rules, Long ruleId) {
        return rules.stream()
                .filter(rule -> Objects.equals(rule.getId(), ruleId))
                .findFirst()
                .orElseThrow(() -> new BusinessException("规则不存在"));
    }

    private OrderRoutingRule buildNewEntity(RuleSaveCmd cmd) { /* 领域赋值 */ return new OrderRoutingRule(); }
    private void applyChanges(OrderRoutingRule current, RuleSaveCmd cmd) { /* 领域赋值 */ }
}
```

---

## 4. Phase 4 可观测等价与 Diff 边界核对表示例

### 1. Diff 边界审计
- 基线参考：`origin/main`（merge-base: `a1b2c3d`）
- 越界修改老文件数：`0`（`scope_audit.py verify` 返回 `[PASS] Zero out-of-scope legacy files modified.`）
- 文件变更总览：
  - 原分支内重构：`OrderRoutingRuleServiceImpl.java`
  - 新拆深模块：`OrderRoutingRuleGateway.java`（统一 SQL/900 分片/显式绕权查询）、`OrderRoutingRulePublishValidator.java`（Notification Pattern 全量发布校验）、`CatalogTargetKey.java` / `RuleEndpoint.java` / `RuleIdentity.java`
  - 明确未动老类：`AbstractLegacyCrudService.java`、`LegacyFlowEntryServiceImpl.java`

### 2. 可观测等价逐项核对

| 核对维度 | 重构前位置 / 行为 | 重构后位置 / 行为 | 结论 | 验证依据 |
|---|---|---|---|---|
| 公开入口与入出参 | `createRule(RuleSaveCmd)` / `updateRule(RuleSaveCmd)` / `validateBeforePublish(Long)` | 签名、返回类型与 `@Transactional` 属性完全不变 | 等价 | 逐行对比公开方法声明与注解 |
| 异常类型与逐字文案 | 抛 `BusinessException`，文案为“计划ID不能为空”“源节点未上架”“源节点已禁选”等 | 全部保持同异常类与逐字一致文案；老类异常包未触碰 | 等价 | 逐条比对字面量与 `import` 声明 |
| 校验模式隔离 | 写路径 Fail-Fast；发布路径 Notification Pattern（全量收集+批量翻译+去重单抛） | 写路径留 `OrderRoutingRuleServiceImpl`；发布路径独立至 `OrderRoutingRulePublishValidator` | 等价 | 确认两者未合并为同一校验函数 |
| 三套禁选策略口径 | create 全量禁选 / update 变更端点 Delta / publish 放行禁选 | `validateEndpointsOnCreateFailFast` / `validateEndpointsOnUpdateDeltaFailFast` / `checkPublishEndpoint` | 等价 | 逐分支核对 `isDisabled()` 触发条件 |
| 数据访问与权限边界 | 散落 `orderRoutingRule.queryRules` + 手写 900 分片 + `bypassOrg=true` | 全部收口至 `OrderRoutingRuleGateway`，显式命名 `findAllByPlanIdBypassingOrgScope` | 等价 | SQL ID、参数 Map、分片常量 `900` 完全一致 |
| 并发与锁边界（TOCTOU） | 无状态校验 → `findEditableForUpdate` → 重读 `existing` | `requireStateless*Params` → `requireEditablePlanLock` → `findAllByPlanIdBypassingOrgScope` | 等价 | 锁前后调用顺序与事务边界零重排 |
| 模块深度、值对象与可见性 | 继承抽象父类、`@Autowired`、9 参数、`"#"` 拼键、`protected` | 构造器 DI、深模块通过 Deletion Test、不可变 `record`、全 `private`/包级 | 达标 | `scope_audit.py verify` 卫生扫描 0 告警 |
| 注释信噪比与静态校验 | 含 `// 判空`、`Q03`/`Q05`/`Q12` | 已改为领域不变量说明（Why）；静态检查 0 错误 | 达标 | 卫生扫描无 `PROCESS_COMMENT`，IDE 诊断 0 错误 |
