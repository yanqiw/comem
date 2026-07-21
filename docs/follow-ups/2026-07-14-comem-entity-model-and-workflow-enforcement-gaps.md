# Comem 业务实体、状态收敛与 Agent Workflow 执行差距

- 状态：Follow-up 分析记录
- 日期：2026-07-14
- 范围：从业务实体和状态模型梳理，到实际使用中的残留状态、Integrator 未执行 review、Codex subagent 绕开 comem 管理等发现
- 性质：现状说明与后续方向，不是已批准的实现规格

## 1. 结论摘要

Comem 当前最准确的产品定位是：**一个可审计的协调账本，加上一个尚未完成的实验性调度器**。它已经能够记录 Assignment、Run、Event、验收合同、Human Brief 和 Attention，但还不能可靠地保证 Agent 团队按照预期状态机执行。

本轮梳理得到五个主要结论：

1. Comem 不需要从“任务系统”变成“摘要系统”。它应继续在同一份 append-only ledger 上提供执行投影、人工恢复投影和注意力投影。
2. Human Resume Brief 只服务于人工重新进入上下文，不应承担 Agent 执行上下文恢复。Agent 应从 Assignment、Event 和项目文档引用恢复工作。
3. `awaiting_review` 和 `needs_fix` 长期残留，不只是看板没有收尾，而是对应 workflow 经常没有被执行。
4. 当前 `codex_subagent` 模式依赖主 Codex Agent 主动同步 comem。长任务和上下文压缩后，这种旁路管理容易漂移。
5. 当前 `comem loop` 尚未成为真实控制循环。它缺少真实 Codex Adapter、持续运行、Run Observer、可靠 review 重试和 `needs_fix` 自动重调度。

因此，下一阶段的优先级应从“更好地展示状态”转向“让状态机真正驱动 Agent 行为”。

## 2. 当前业务实体

### 2.1 持久化实体

SQLite 中当前有十类核心持久化实体：

| 实体 | 表 | 作用 | 是否承载业务状态 |
| --- | --- | --- | --- |
| Workspace | `workspaces` | 一组相关 Team 和 Assignment 的项目边界 | 是 |
| Actor | `actors` | Agent、Integrator 或 Human 的身份与能力记录 | 是 |
| Team | `teams` | 一次协作活动或工作流的组织边界 | 是，但当前只有很弱的生命周期 |
| Assignment | `assignments` | 可领取、执行、交付和验收的工作单元 | 是 |
| Run | `runs` | Assignment 的一次执行尝试 | 是 |
| Event | `events` | 追加式事实记录，包括进展、handoff、review 和 intervention | Event 自身有分类状态，但不做原地流转 |
| Acceptance Contract | `acceptance_contracts` | 目标级验收合同 | 是 |
| Contract Invariant | `contract_invariants` | 合同冻结后的可验证条件 | 无独立状态 |
| Contract Verification | `contract_verifications` | 对 Invariant 的一次验证结果 | 结果为 `passed`、`failed` 或 `error` |
| Contract Deviation | `contract_deviations` | 合同偏差和 blocker | 是，但生命周期不完整 |

实体关系如下：

```mermaid
flowchart LR
    W["Workspace"] --> T["Team"]
    T --> A["Assignment"]
    A --> R["Run"]
    R --> E["Event"]
    AC["Acceptance Contract"] --> A
    AC --> I["Contract Invariant"]
    I --> V["Contract Verification"]
    AC --> D["Contract Deviation"]
    Actor["Actor"] --> A
    Actor --> R
    Actor --> E
    E -. "派生" .-> Brief["Human Resume Brief"]
    E -. "派生" .-> Attention["Human Attention"]
    A -. "派生" .-> Board["Assignment Board"]
    AC -. "派生" .-> Governance["Governance Board"]
```

数据库定义见 [`store.py`](https://github.com/yanqiw/comem/blob/main/src/coordination_memory_mcp/store.py#L2745)。

### 2.2 不是独立表的业务概念

以下概念是 Event 或读取投影，不是新的事实表：

| 概念 | 当前实现 |
| --- | --- |
| Handoff | `handoff_submitted` Event |
| Review | `integrator_review` Event，通过 `reviewed_event_id` 指向被审事件 |
| Intervention | `intervention_requested` 与 `intervention_responded` Event |
| Human Resume Brief | 每个 Run 最新的 `human_brief_updated` Event 投影 |
| Human Attention | 每个 `(run_id, dedupe_key)` 最新的 `attention_raised` 投影，加上未解决 Intervention 派生的红色项 |
| Assignment Board | Assignment 状态到看板分栏的读取投影 |
| Governance Board | Contract 状态、验证和 open blocker 的读取投影 |
| Accepted Projection | Integrator 已接受 Event 和已接受 Contract 的投影 |

这保持了一个重要原则：**事实只追加一次，Brief、Attention 和看板都可以重建或丢弃。**

## 3. 当前实体状态与实际流转

### 3.1 Assignment

声明的 Assignment 状态为：

```text
proposed, ready, claimed, running,
awaiting_human, awaiting_approval, awaiting_review,
needs_fix, blocked,
accepted, rejected, cancelled, superseded
```

当前实际业务流转主要是：

```mermaid
stateDiagram-v2
    [*] --> ready: create_assignment
    ready --> claimed: claim_assignment
    claimed --> running: heartbeat_run
    running --> awaiting_human: request_intervention
    awaiting_human --> running: respond_intervention
    running --> awaiting_review: submit_handoff
    awaiting_review --> accepted: accept/review
    awaiting_review --> rejected: reject/review
    awaiting_review --> needs_fix: review needs_fix
    needs_fix --> claimed: retry claim
    ready --> cancelled: cancel_assignment
    running --> cancelled: cancel_assignment
    ready --> superseded: supersede_assignment
    running --> superseded: supersede_assignment
```

这里需要区分“状态已声明”和“存在正式写入路径”：

- `proposed` 存在于 Assignment 状态集合，但创建 Assignment 时直接写入 `ready`；`proposed` 实际用于创建 Event。
- `awaiting_approval` 能被读取和保留，但当前没有公开业务动作负责进入该状态。
- `blocked` 能被看板展示，`claim_assignment` 也会拒绝领取，但没有正式的 block/unblock 工具。
- `superseded` 被当作终态处理，但当前 `claim_assignment` 的拒绝集合没有包含它，存在被重新领取的风险。

### 3.2 Run

声明的 Run 状态为：

```text
claimed, running, awaiting_human, awaiting_approval, stalled,
completed_gate_passed, completed_gate_failed,
failed, cancelled, superseded
```

当前正式流程能够稳定进入：

- `claimed`
- `running`
- `awaiting_human`
- `completed_gate_passed`
- `completed_gate_failed`
- `cancelled`
- `superseded`

`awaiting_approval`、`stalled` 和 `failed` 已被定义和展示，但没有完整的自动检测或公开工具流转。

### 3.3 Event

Event 是不可变事实。Review 不会修改原 Handoff，而是追加一个新的 `integrator_review` Event：

```text
handoff_submitted
    status = completed_gate_passed

integrator_review
    reviewed_event_id = <handoff event>
    status = integrator_accepted | integrator_rejected | needs_fix
```

这意味着 Agent 的 `completed_gate_passed` 只是交付提议，不是 accepted truth。

### 3.4 Acceptance Contract

声明的 Contract 状态为：

```text
drafting, criteria_sealed, verifying, repair_ready,
awaiting_acceptor, accepted, awaiting_human,
rejected, cancelled
```

当前主要流转为：

```mermaid
stateDiagram-v2
    [*] --> drafting
    drafting --> criteria_sealed: seal
    criteria_sealed --> verifying: first verification
    verifying --> awaiting_acceptor: all required passed and no blocker
    verifying --> repair_ready: failing and retry available
    repair_ready --> verifying: repair and re-verify
    verifying --> awaiting_human: max attempts or no progress
    awaiting_acceptor --> accepted: accept_contract
    awaiting_acceptor --> awaiting_human: reject_contract
    criteria_sealed --> drafting: reopen_contract
    verifying --> drafting: reopen_contract
```

`reject_contract` 会追加 `contract_rejected` Event，但 Contract 实体进入的是 `awaiting_human`，而不是已声明的 `rejected`。`cancelled` 也没有公开的 cancel Contract 流程。

### 3.5 Contract Deviation

Deviation 当前只能：

```text
open -> waived
```

它缺少 `remediating`、`resolved`、`superseded` 等状态。这会导致一个已经通过后续设计或实现解决的 blocker，仍然以 `open` 形式长期显示。

## 4. 当前派生投影及其语义边界

### 4.1 Human Resume Brief

Human Resume Brief 是一分钟可读的人工状态摘要，包含当前目标、阶段、最近进展、决策与风险、是否需要人工介入和下一步。

它的边界是：

- 服务人工重新进入任务背景；
- 不改变 Assignment 或 Run 状态；
- 不自动产生 Attention；
- 不作为 Agent 执行上下文恢复源。

Agent 恢复应读取 Assignment 合同、Event 历史和 `metadata.context_refs` 指向的项目 Markdown。

### 4.2 Human Attention

Human Attention 回答的是“人是否需要看”，不是“Agent 当前做到哪一步”。

- 红色：未解决的 blocking Intervention，工作不能安全继续。
- 黄色：工作可以继续，但建议人在下一个 digest 查看。
- 绿色：同一 `dedupe_key` 的问题已经解决。

“更新人类状态”是刷新 Brief；“需要人的注意力”是创建 Attention 或 Intervention。两者互不派生。

### 4.3 三种容易混淆的 Attention

当前界面实际存在三种不同读取模型：

| 界面概念 | 数据来源 | 真实含义 |
| --- | --- | --- |
| Human Attention | Attention 与 Intervention Event | 人现在或稍后是否需要查看 |
| Assignment Needs attention | Assignment 状态 | 工作流是否处于异常或待处理分栏 |
| Governance Needs attention | Contract 状态、验证与 open blocker | 验收合同是否需要修复、决策或解除 blocker |

它们使用相似名称，但不是同一个业务概念。此前出现“下方 Governance 有 blocker、上方 Human Attention 为空”，就是因为 Contract Deviation 不会自动进入 Human Attention。

## 5. 实际数据中观察到的症状

以下为 2026-07-14 对本机 comem 数据的只读快照，不代表之后不会继续变化。

### 5.1 P2.K5 Team

`p2-k5-schema-governed-graph` 当时包含：

| 状态 | 数量 |
| --- | ---: |
| accepted | 52 |
| awaiting_review | 12 |
| needs_fix | 1 |
| ready | 7 |
| rejected | 7 |
| running | 1 |

12 个 `awaiting_review` 中，11 个是 7 月 7 日至 9 日提交的历史任务，只有 1 个是 7 月 14 日的新任务。这说明看板把历史遗留和当前行动项混在了一起。

代表性记录：

- `p2-k5-hotfix-kadmin-schema-version-freeze-20260707` 已完成测试、构建和 ACK rollout，并在 7 月 8 日提交 handoff，但没有后续 Integrator review，因此一直停留在 `awaiting_review`。
- `p2-k5-abox-pg-impl-05-worker-20260712` 经历了 8 次 Run 和多轮 `needs_fix`。后续拆出了新的修复与独立 review Assignment，但主 Assignment 不会因为子任务完成而自动收敛。

### 5.2 已归档 Workspace

已归档的 `P4 Recovery` Workspace 当时仍有：

- 6 个 `needs_fix`
- 1 个 `ready`
- 1 个 `running`

这是因为 `archive_workspace` 只修改 Workspace 自身状态，不会处置下属 Assignment，也不会把它们移出状态统计。

### 5.3 Contract blocker

Contract `p2-k5-qmd-native-abox-goal-20260710` 曾有一个 open blocker Deviation。人和 Agent 后续已经讨论并转向 PostgreSQL 方案，但没有可表达“已修复”或“已被新方案替代”的 Deviation 状态，所以 Governance 仍然把它视为 blocker。

## 6. 为什么 `awaiting_review` 和 `needs_fix` 不会自然消失

### 6.1 `awaiting_review` 需要正式决策

`submit_handoff` 只会把 Assignment 改成 `awaiting_review`。只有 Integrator 调用 review 工具后，Assignment 才能进入 `accepted`、`rejected` 或 `needs_fix`。

这个严格规则本身是正确的：Agent 不应自我验收。问题是系统没有可靠保证 Integrator review 一定会发生。

### 6.2 `needs_fix` 需要重新领取和再次交付

`needs_fix` 不是终态。当前预期是：

```text
needs_fix
  -> claim_assignment 创建新 Run
  -> 修复
  -> submit_handoff
  -> awaiting_review
  -> Integrator 再次决策
```

如果修复工作被拆成新的 Assignment，旧 Assignment 不会自动知道自己已经被覆盖，因为 `parent_assignment`、`depends_on`、`correction_of` 等通常只是 metadata，没有状态机语义。

### 6.3 整体任务完成不是一等业务事件

“整体任务已经完成”通常只存在于 Codex 对话或人的认知中。当前没有完整的 `complete_team`、`close_scope` 或 Goal completion barrier 来扫描并处置剩余 Assignment。

因此可能出现：

```text
实际代码、部署或文档已经完成
           !=
Comem 中每个 Assignment 都已正式收敛
```

## 7. 更深层根因：Workflow 没有真正控制 Agent

状态残留暴露出的核心问题不是 UI，而是控制权位置错误。

当前实际结构更接近：

```text
Codex 主 Agent
  ├─ 自行 spawn/manage subagent
  ├─ 自行判断何时继续下一项
  ├─ 自行判断何时向用户报告完成
  └─ 记得时才同步 comem

Comem
  └─ 被动接收 claim、heartbeat、handoff、review 等记录
```

Comem 没有处于 Agent 执行的必经路径，因此无法保证 workflow 被执行。

### 7.1 当前 `comem loop` 与目标设计的差距

| 目标能力 | 当前实现 | 影响 |
| --- | --- | --- |
| 长期轮询 | `LoopRunner` 有 `run_forever()`，但 CLI 始终调用 `run_once()` | `comem loop --poll-interval ...` 实际只执行一个 tick |
| 调度 `needs_fix` | Scheduler 只选择 `ready` 分栏 | `needs_fix` 不会自动进入修复循环 |
| 持续 review nudge | 同一 pending Event 记录一次 nudge 后永久去重 | Integrator 第一次未决策后不会再次被唤醒 |
| 使用 `review_nudge_interval` | 参数已定义，但 Runner 未使用 | 无法形成超时和重试语义 |
| 真实 Codex Thread Adapter | `CodexAppServerAdapter` 的 start/resume/turn 方法仍抛出未实现 | Loop 不能真正拥有 Codex 调度权 |
| Run Observer | 只存在于设计文档 | 无法发现 turn 已结束但未 handoff，也无法稳定 heartbeat |
| Resume/interrupt | Command 类型已声明，Runner 未实现对应调度 | 长任务恢复和停止依赖外部 Agent |
| Completion barrier | 不存在 | 主 Agent 可以在 ledger 未收敛时向用户报告整体完成 |

相关实现：

- [`loop_runner.py`](https://github.com/yanqiw/comem/blob/main/src/coordination_memory_mcp/loop_runner.py#L34)
- [`loop_adapters.py`](https://github.com/yanqiw/comem/blob/main/src/coordination_memory_mcp/loop_adapters.py#L93)
- [`cli.py`](https://github.com/yanqiw/comem/blob/main/src/coordination_memory_mcp/cli.py#L110)
- [`test_loop_runner.py`](https://github.com/yanqiw/comem/blob/main/tests/test_loop_runner.py#L134)

### 7.2 `codex_subagent` 模式的结构性漂移

`codex_subagent` 被设计为默认模式，因为它交互顺畅。但这个选择把调度权留在 Codex 主对话中，comem 只能依赖提示词要求主 Agent 另外记录：

- claim
- heartbeat
- handoff
- review
- retry
- close/supersede

Codex 的 subagent 工具生命周期与 comem 没有技术连接。Comem 不能拦截 subagent 创建、完成、失败或被替代，也不能阻止主 Agent绕过 ledger 继续工作。

### 7.3 为什么高智能 Coding Agent 更容易放大问题

高自主 Agent 会优先选择完成用户目标的最短路径：启动 subagent、读取结果、修改代码、验证并继续。Comem 更新如果只是额外行政动作，就容易在以下情况被跳过：

- 长时间运行导致上下文压缩；
- 主 Agent 同时管理多个 subagent；
- 新的用户指令改变了当前工作焦点；
- subagent 已经在对话中返回足够证据，主 Agent认为无需再查账本；
- 修复通过新的 Assignment 完成，但旧 Assignment 没有显式关系；
- Agent 已经可以完成真实工作，账本更新不会阻塞它。

这不是单纯增加提示词或提醒可以可靠解决的问题。能力越强，越需要让关键治理动作成为技术关口，而不是行为建议。

## 8. 当前两个执行模式的真实保证

| 模式 | 当前真实语义 | 保证等级 |
| --- | --- | --- |
| `codex_subagent` | Codex 主 Agent 自行调度 subagent，主动把生命周期同步给 comem | Best-effort 观察模式 |
| `comem_loop` | Fake Adapter 可验证命令选择和账本写入；真实 Codex Adapter 尚未完成 | 实验性调度骨架 |

两种模式目前都不能提供“状态机必然驱动 Agent”的强保证。

后续应明确区分：

- **Observed mode**：外部 Agent 自己调度，comem 只观察，允许出现 unmanaged work。
- **Governed mode**：Controller 拥有 Worker 和 Integrator turn 的调度权，所有状态变化都经过可重试的工作队列。

如果用户明确要求“使用 comem 管理 agent team”，应该进入 Governed mode。若运行环境没有可用 Adapter，应明确失败或降级为 Observed mode，而不是表现为同等级保证。

## 9. 建议的目标控制模型

核心原则是：**Integrator 负责做判断，Controller 负责保证判断一定被调度。**

Integrator 是一个角色，不应被假设成永远轮询的后台进程。

```mermaid
flowchart TD
    Human["Human / Planner"] --> Controller["Comem Controller"]
    Controller -->|"Worker Job"| Worker["Codex Worker"]
    Worker -->|"heartbeat / handoff"| Ledger["Append-only Ledger"]
    Ledger -->|"handoff event"| Controller
    Controller -->|"Review Job"| Integrator["Codex Integrator"]
    Integrator -->|"accept / reject / needs_fix"| Ledger
    Ledger -->|"needs_fix"| Controller
    Controller -->|"Repair Job"| Worker
    Ledger --> Projections["Board / Brief / Attention / Governance"]
```

### 9.1 状态驱动动作

| Ledger 状态或事件 | Controller 必须产生的动作 | 完成确认条件 |
| --- | --- | --- |
| `ready` Assignment | 创建并派发 Worker Job | Run 已绑定真实 Agent turn |
| Worker turn 结束但无 handoff | 重新唤醒同一 Worker 或标记执行失败 | Handoff、明确失败或人工介入 |
| `handoff_submitted` | 创建持久化 Review Job | 对应 `reviewed_event_id` 出现正式决策 |
| Integrator turn 结束但无决策 | Review Job 不 ack，按退避策略重试 | accept、reject、needs_fix 或 intervention |
| `needs_fix` | 根据 review 决策创建 Repair Job | 新 Run 被 claim，或显式转为 follow-up/cancel/supersede |
| `accepted`、`rejected`、`cancelled`、`superseded` | 停止该 Assignment 的调度 | 终态已记录 |
| 请求完成 Team/Scope | 执行 Completion Barrier | 所有非终态 Assignment 都有正式 disposition |

### 9.2 Review Job 不能只是一次性提示

Review nudge 应升级为有生命周期的持久化工作项：

```text
pending -> leased -> running -> succeeded
                    -> retry_wait -> pending
                    -> awaiting_human
```

只有检测到实际 review decision 后才能 ack。仅仅“已经给 Integrator 发过一条消息”不能算完成。

### 9.3 `needs_fix` 决策需要携带下一步

建议让 `needs_fix` review 同时明确以下 disposition 之一：

- `retry_same_assignment`
- `create_follow_up_assignment`
- `await_human`
- `cancel`
- `supersede`

Controller 根据 disposition 自动创建下一步，而不是等待 Integrator 在未来回忆起这个任务。

### 9.4 Completion Barrier

Team 或整体任务结束前，Controller 应生成收敛清单：

```text
已正式验收              -> accepted
成果被后续任务替代       -> superseded，并记录替代者
任务不再需要             -> cancelled
handoff 仍未审           -> 创建或恢复 Review Job
仍需修复                 -> 创建或恢复 Repair Job
仍需人工判断             -> 阻止完成并集中生成 Decision Packet
```

不能因为整体目标看起来完成，就把所有 `awaiting_review` 自动改为 `accepted`。这会破坏验收可信度。

## 10. 建议的后续实施优先级

### P0：修正能力边界

1. 在 CLI、README 和 Dashboard 明确 `comem loop` 的实验状态。
2. 非 dry-run 场景不应默认使用 Fake Adapter 改变真实 Assignment 状态。
3. Dashboard 显示 Controller 是否在线、最后 tick、Adapter 能力和 unmanaged work 数量。

### P1：补齐最小工作流闭环

1. CLI 在未指定 `--once` 时真正运行 `run_forever()`。
2. 实现真实 Codex Thread Adapter。
3. 实现 Run Observer，观察 turn、heartbeat、handoff 和异常退出。
4. 将一次性 review nudge 替换为可 ack、可超时、可重试的 Review Job。
5. 为 `needs_fix` 增加 Repair Job 和明确 disposition。
6. 实现 `resume_assignment` 和受控 `interrupt_run`。

### P2：补齐整体生命周期

1. 增加 Team 或 Scope 的完成状态与 Completion Barrier。
2. 把 parent、depends-on、supersedes、correction-of 等关系从自由 metadata 提升为受约束关系。
3. 增加 Deviation 的 `remediating`、`resolved` 和 `superseded` 生命周期。
4. 修复 `superseded` Assignment 仍可能被 claim 的一致性问题。

### P3：优化读取投影

1. 活动看板默认突出当前可行动项。
2. 关闭时遗留项单独折叠展示，不与当前 `needs_fix` 混在一起。
3. 将 Human Attention、Workflow Exceptions 和 Contract Governance 使用不同名称。
4. 只有真正需要人介入的状态进入人类 Attention；历史残留不应持续占用注意力。

## 11. 必须保持的约束

后续增强 Controller 时，仍应保持以下原则：

- 不自动接受 Agent 的 Handoff。
- Integrator 决策仍是 accepted truth 的唯一来源。
- Event 继续 append-only，不通过覆盖历史制造“干净状态”。
- Human Resume Brief 只服务人工恢复，不绑定 Agent 执行恢复。
- Brief freshness 与 Attention 独立。
- Agent 的长期执行上下文继续保存在项目 Markdown，comem 只保存引用和生命周期事实。
- 关闭 Team 或 Scope 时不硬删除历史 Assignment 和 Event。
- Controller 负责调度和重试，不替代 Integrator 做业务判断。

## 12. 待单独设计的决策

以下问题需要在实现前形成独立规格：

1. Governed mode 是否应成为“使用 comem 管理 agent team”时的默认模式。
2. Codex 的真实集成面采用 App Server、Codex 插件/连接器，还是其他本地 Thread Bridge。
3. Review Job、Repair Job 和 Command Journal 使用独立表，还是继续完全由 Event 投影生成。
4. Team、Workspace、Acceptance Contract 与用户认知中的“整体任务”如何建立明确的一对一或多对一关系。
5. `needs_fix` 默认重试同一个 Assignment，还是默认生成有 lineage 的 Repair Assignment。
6. Observed mode 下如何识别和展示未经过 comem claim 的 unmanaged subagent work。

## 13. 相关文档

- [Concepts & governance model](../concepts.md)
- [Tool reference](../tools.md)
- [Agent Coordinator Loop Design Principles](../design/agent-coordinator-loop-principles.md)
- [Local Codex Loop Detailed Design](../design/local-codex-loop-detailed-design.md)
- [Human Attention and Status Brief implementation plan](../superpowers/plans/2026-07-12-human-attention-status-brief.md)

## 14. 当前产品判断

当前 comem 已经能够回答：

- 有哪些任务；
- 谁领取过；
- 发生过哪些事件；
- 哪些交付被正式接受；
- 哪些合同验证失败或存在 blocker；
- 人如何快速了解状态以及是否需要介入。

但它还不能可靠保证：

- 每个 Handoff 都会被 Integrator 审核；
- 每个 `needs_fix` 都会被重新调度；
- 长时间运行的 Codex Agent 不会绕开 ledger；
- Team 或整体任务完成前所有子任务都会正式收敛；
- `comem loop` 能持续拥有并恢复真实 Codex Agent turn。

这一区分应成为后续设计和产品文档的基础。
