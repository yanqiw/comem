# Human Attention 关闭流程断点

- 状态：Follow-up 调查记录
- 日期：2026-07-16
- 范围：Human Attention 已经进入实际使用后，人与 Agent 已处理事项仍停留在 Attention 看板的问题
- 性质：现状证据、根因判断与后续设计方向，不包含数据修复或代码实现
- 数据来源：本机 Dashboard 实际读取的 `coordination-next.sqlite3` 只读快照

## 1. 结论摘要

当前 Human Attention 已经具备生成和读取路径，但关闭路径存在真实断点。

问题不只是 Integrator 忘记调用 `respond_intervention`。更深层的原因是当前模型把两个不同动作绑定在一起：

1. 记录“人已经回答或事项已经处理”；
2. 把原 Assignment 和原 Run 从 `awaiting_human` 恢复为 `running`。

`respond_intervention` 只能同时完成这两个动作。因此，当人的决定通过新 Assignment、替代方案或外部动作落实时，系统没有合适的方式只关闭原 Attention，而不错误地恢复原 Run。

2026-07-16 的实际数据已经出现这一情况：Task 11A 的人类授权已被记录，后续 Task 11B 已创建并持续执行，但 Task 11A 的原 Intervention 没有 `intervention_responded`，原 Assignment 仍为 `awaiting_human`，所以红色 Attention 继续显示。

因此，这是一项**业务状态模型和 workflow 执行共同造成的关闭断点**，不是单纯的 Dashboard 展示问题。

## 2. 当前数据快照

数据库当时包含：

| Event | 数量 |
| --- | ---: |
| `attention_raised` | 5 |
| `human_brief_updated` | 90 |
| `intervention_requested` | 36 |
| `intervention_responded` | 19 |

36 个 Intervention Request 的当前投影结果为：

| 投影结果 | 数量 | 含义 |
| --- | ---: | --- |
| `explicitly_responded` | 19 | 有明确指向原 Request 的 `intervention_responded` |
| `hidden_terminal_assignment` | 12 | 没有明确响应，但 Assignment 进入终态后被看板过滤 |
| `hidden_non_active_run` | 1 | 没有明确响应，但原 Run 已不是 active Run |
| `hidden_run_not_waiting` | 2 | 没有明确响应，但 Run 已离开等待状态 |
| `visible_open` | 2 | 仍满足红色 Attention 的全部展示条件 |

这说明当前系统里只有 19 个 Intervention 被正式关闭；另有 15 个只是因为生命周期变化而从看板消失，并没有留下明确的 Resolution 事实。

### 2.1 当前可见的两个红色项

`p2-k5-schema-governed-graph` 当时显示两个红色 Human Attention：

| Assignment | Request Event | 当前状态 | 判断 |
| --- | --- | --- | --- |
| `p2-k5-abox-pg-impl-10b-qmd-role-topology-20260715` | `evt_62c42cacf7464591bc8a0d4684a4d532` | Assignment/Run 都是 `awaiting_human` | 尚未发现对应决策或后续处置证据，暂时应视为真正未处理 |
| `p2-k5-abox-query-test-suites-migration-gate-20260715` | `evt_1e9242d758354f768f6f8b47173cd75f` | Assignment/Run 都是 `awaiting_human` | 已经通过人类授权和后续 Task 11B 处理，但原 Request 未关闭，属于确认的陈旧 Attention |

### 2.2 Task 11A 的确认性证据

Task 11A 的实际事件顺序为：

```mermaid
sequenceDiagram
    participant W as "Task 11A Worker"
    participant L as "Comem Ledger"
    participant H as "Human"
    participant I as "Integrator"
    participant F as "Task 11B Follow-up"

    W->>L: intervention_requested<br/>evt_1e9242...
    L->>L: Task 11A = awaiting_human
    H->>I: 授权 Task11A 生产修复第三轮
    I->>L: human_authorization_recorded
    I->>L: create Task 11B
    F->>L: claim / repair / handoff / review
    Note over L: 没有 intervention_responded<br/>指向 evt_1e9242...
    L->>L: Task 11A 仍为 awaiting_human
    L-->>H: 原红色 Attention 继续显示
```

关键证据：

- 原 Request：sequence `4546`，Event `evt_1e9242d758354f768f6f8b47173cd75f`。
- 人类授权：sequence `4568`，`human_authorization_recorded`，记录了“授权 Task11A 生产修复第三轮”。
- 后续 Assignment：`p2-k5-abox-query-governance-p1-repair-20260716`，即 Task 11B。
- Task 11B 已经历多次 Intervention 的请求和正式响应，并继续执行。
- 但没有任何 `intervention_responded.reviewed_event_id` 指向 Task 11A 的原 Request。

人的决定已经进入 Ledger，后续工作也已经启动；只是这两个事实没有被状态机解释成“关闭原 Intervention”。

## 3. 当前 Attention 关闭机制

### 3.1 黄色和绿色 Attention

黄色 Attention 由 Agent 调用 `raise_attention(level="yellow")` 产生。当前关闭方式是：

```text
同一个 run_id
+ 同一个 dedupe_key
+ 新的 level = green
= 原黄色问题被绿色投影替代
```

读取时，系统使用 `(run_id, dedupe_key)` 选择最新 Event。绿色默认不显示，但仍计入统计。

这条路径有三个限制：

1. 绿色必须由同一个 active、mutable Run 写入；Run 已完成后不能再补写。
2. 相同 `dedupe_key` 如果出现在新的 Run 或 Follow-up Assignment，不会关闭原 Run 的黄色项。
3. Assignment 进入终态会直接隐藏 Attention，但不会写入独立的 Resolution 事实。

相关实现见 [`raise_attention`](https://github.com/yanqiw/comem/blob/main/src/coordination_memory_mcp/store.py#L1019) 和 [`get_attention_board`](https://github.com/yanqiw/comem/blob/main/src/coordination_memory_mcp/store.py#L1088)。

### 3.2 红色 Attention

红色 Attention 由 `intervention_requested` 派生：

```mermaid
stateDiagram-v2
    running --> awaiting_human: request_intervention
    awaiting_human --> running: respond_intervention
```

当前只有 `respond_intervention` 能正式关闭红色项。它要求：

- 指定原 `run_id`；
- 指定原 `reviewed_event_id`；
- 原 Run 仍是 Assignment 的 active Run；
- 原 Run 仍处于 `awaiting_human` 或 `awaiting_approval`；
- 响应成功后，原 Run 和原 Assignment 都被强制改回 `running`。

相关实现见 [`respond_intervention`](https://github.com/yanqiw/comem/blob/main/src/coordination_memory_mcp/store.py#L1259) 和 [`_validate_intervention_review_target`](https://github.com/yanqiw/comem/blob/main/src/coordination_memory_mcp/store.py#L3275)。

## 4. 已确认的关闭流程断点

### 4.1 人类回答没有自动关联原 Request

人可以在 Codex 对话中批准或拒绝，Integrator 也可以把该决定记录成普通 Event、创建新 Assignment 或直接继续工作。但这些动作不会自动生成：

```text
intervention_responded.reviewed_event_id = <原 intervention_requested>
```

是否关闭完全依赖 Integrator 记住原 Event ID，并显式调用正确工具。

### 4.2 “已处理”不等于“恢复原 Run”

人的处理结果可能是：

- 恢复原 Run；
- 创建 Follow-up Assignment；
- 使用另一个现有 Assignment 继续；
- 接受替代方案；
- 拒绝继续；
- 判断无需处理；
- 通过外部操作解决；
- 原问题已被新的事实替代。

当前 `respond_intervention` 只能表达第一种情况。对其他情况调用它会错误地把原 Assignment 恢复到 `running`。

### 4.3 关闭范围被固定在同一个 Run

红色关闭必须指向同一个 Run 中的 Request；黄色关闭按 `(run_id, dedupe_key)` 聚合。系统没有跨 Run、跨 Assignment 的 Resolution 关系。

因此，新建 Task 11B 可以落实 Task 11A 的人类决定，却不能关闭 Task 11A 的 Attention。

### 4.4 投影隐藏代替了正式关闭

当前读取投影会在以下情况下隐藏未响应的 Intervention：

- Assignment 进入 `accepted`、`rejected`、`cancelled`、`superseded` 或 `blocked`；
- 原 Run 不再是 active Run；
- Run 不再处于等待状态。

这能避免看板充满历史项，但同时掩盖了流程是否真正收敛。当前数据中有 15 个 Intervention 没有正式响应，只是被投影过滤。

### 4.5 Dashboard 没有关闭动作

Dashboard 对 Attention 只有只读 GET API。唯一的写操作是 Archive Workspace。用户不能在 Attention 卡片上选择“已处理”“由 Follow-up 接管”或“无需继续”。

### 4.6 Agent 协议没有关闭不变量

最新 `AGENTS.md` 已说明如何创建黄色、绿色和红色 Attention，也列出了 `respond_intervention`，但没有要求：

> 当人类回答后，必须先对原 Request 记录明确 Resolution，再恢复、替代或创建后续工作。

它也没有说明 Follow-up Assignment 应如何处置原 Intervention 和原 Assignment。

### 4.7 Controller 没有收敛检查

当前没有后台 Controller 检查以下异常：

```text
已经记录 human_authorization
+ 已创建引用原 Intervention 的 Follow-up
+ 原 Intervention 仍未响应
= closure gap
```

因此，协议遗漏不会被系统发现或修复。

## 5. 建议的目标模型

### 5.1 将“记录解决”与“恢复执行”分开

建议增加独立的 Resolution Event，例如：

```text
attention_resolved
```

或扩展为语义更明确的：

```text
intervention_resolved
```

建议字段：

| 字段 | 作用 |
| --- | --- |
| `reviewed_event_id` | 指向原 Attention 或 Intervention Request |
| `resolution` | 人的决定或最终处理说明 |
| `disposition` | 结构化关闭方式 |
| `resolved_by_actor_id` | 谁确认已处理 |
| `linked_assignment_id` | 可选，接管问题的 Follow-up Assignment |
| `linked_run_id` | 可选，实际继续工作的 Run |
| `source_event_ids` | 授权、决策、实现或验证证据 |

建议的 `disposition`：

```text
resume_same_run
follow_up_created
superseded
declined
no_action_required
resolved_externally
```

只有 `resume_same_run` 才应该把原 Run 和 Assignment 改回 `running`。其他 disposition 只记录关闭事实，并由独立生命周期动作决定原 Assignment 是 `superseded`、`cancelled`、继续等待还是其他状态。

### 5.2 保持向后兼容

现有 `respond_intervention` 可以继续保留，并等价于：

```text
resolve intervention with disposition = resume_same_run
+ transition original Run to running
```

新增工具负责其他关闭方式，避免破坏已有调用方。

### 5.3 投影优先读取明确 Resolution

建议的投影规则：

1. 有显式 Resolution：关闭，并保留 disposition 和证据。
2. 没有显式 Resolution，但 Assignment 已终态：显示为 `implicitly_closed` 审计异常，默认可折叠，而不是假装已正式处理。
3. 没有 Resolution 且仍阻塞 active Run：继续显示红色。
4. Follow-up 已接管但原 Request 未解决：显示 workflow exception，促使 Integrator补记 Resolution。

### 5.4 Controller 强制执行关闭不变量

当 Integrator处理人类回复时，控制循环应一次性完成：

```mermaid
flowchart TD
    H["Human response"] --> I["Integrator decision"]
    I --> R["Resolve original Attention"]
    R --> D{"Disposition"}
    D -->|"resume_same_run"| A["Resume original Run"]
    D -->|"follow_up_created"| F["Create/link Follow-up"]
    D -->|"superseded"| S["Supersede original Assignment"]
    D -->|"declined / no_action"| C["Close without execution"]
    A --> B["Refresh Brief"]
    F --> B
    S --> B
    C --> B
```

Team 或 Scope 完成前的 Completion Barrier 还应检查：

- 是否存在 active、未解决的红色 Attention；
- 是否存在有后续处置证据但没有 Resolution 的原 Intervention；
- 是否存在非终态 `awaiting_human` Assignment 已被 Follow-up 接管。

## 6. 建议的实施优先级

### P0：修复协议和可观察性

1. 在 `AGENTS.md` 模板中增加关闭不变量。
2. Dashboard 显示原 Request Event ID、创建时间和关联 Run。
3. 增加“可能已由 Follow-up 接管”的 workflow exception 检测。
4. 不要自动把所有旧红色项标记为已解决。

### P1：增加正式 Resolution 能力

1. 增加 `resolve_intervention` 或通用 `resolve_attention` 工具。
2. 支持上述 disposition 和关联 Assignment/Run。
3. 将状态转换与 Resolution Event 分离。
4. 为同 Run、跨 Run、跨 Assignment、终态后补记和幂等重放增加测试。

### P2：接入 Controller 与 Dashboard

1. Controller 在人类回复后强制产生 Resolution。
2. 创建 Follow-up 时必须关联并处置原 Attention。
3. Dashboard 提供结构化关闭动作，但仍写入 append-only Event，不直接删除历史。
4. 增加 unresolved、implicitly closed、resolved by follow-up 的审计视图。

## 7. 当前数据的建议处置

本次 follow-up 只记录问题，不修改实际 comem 数据。

对当前两个可见红色项，建议分别处理：

- Task 11A：已确认由 Task 11B 接管。待 Resolution 能力补齐后，应以 `follow_up_created` 关闭原 Request，并关联 Task 11B；不应使用现有 `respond_intervention` 简单恢复原 Run。
- Task 10B：尚未发现已处理证据，应继续保持红色，直到人明确选择 topology 或给出其他 disposition。

在正式能力实现前，如果必须清理 Task 11A 看板，可以将原 Assignment 明确 `superseded` 并记录关联 Task 11B 的 Event。这样会隐藏红色项，但仍只是临时数据卫生手段，不等价于正式的 Attention Resolution。

## 8. 验收标准

后续修复至少应满足：

1. 人回答后可以关闭原 Attention，而不必恢复原 Run。
2. Follow-up Assignment 可以正式接管并关闭原 Request。
3. 每次关闭都留下 actor、时间、disposition、说明和证据引用。
4. 重复 Resolution 幂等；冲突 disposition 被拒绝。
5. 原 Assignment 终态不会静默伪装成正式 Resolution。
6. Dashboard 默认不再显示已正式解决的项，但可以审计历史。
7. Completion Barrier 能发现“人已处理、后续已开始、原 Attention 未关闭”的流程断点。
8. 现有 `respond_intervention` 调用保持兼容，并继续支持恢复同一 Run。

## 9. 相关记录

- [Comem 业务实体、状态收敛与 Agent Workflow 执行差距](./2026-07-14-comem-entity-model-and-workflow-enforcement-gaps.md)
- [Human Attention and Status Brief implementation plan](../superpowers/plans/2026-07-12-human-attention-status-brief.md)
- [Tool reference](../tools.md)
