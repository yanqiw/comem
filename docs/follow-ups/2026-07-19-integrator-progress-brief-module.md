# Integrator 进展简报模块

- 状态：Follow-up 需求与设计方向记录
- 日期：2026-07-19
- 范围：为 Team／整体目标增加一份由 Integrator 维护的一分钟进展简报
- 性质：内部设计输入，不是已批准的实现规格

## 1. 结论摘要

Comem 需要增加一个 **Integrator Progress Brief（Integrator 进展简报）** 模块，帮助人快速掌握一个 Team／整体目标的当前进展。

它是现有功能之上的新增读取投影，不改变 Comem 以 Assignment、Run、Event 和验收状态为核心的业务模型，也不替代现有看板。

新简报与现有 Human Resume Brief 的区别是：

- 现有 Human Resume Brief 属于单个 Run，由执行 Agent 更新，说明“这个执行过程做到哪里”；
- 新的 Integrator Progress Brief 属于整个 Team，由 Integrator 更新，说明“整体目标目前进展如何”；
- Human Attention 继续只回答“人是否需要介入或关注”，不承担进展汇总。

推荐在 Team 看板顶部展示最新一份 Integrator 进展简报。底层仍采用 append-only Event 记录历史，读取时只返回该 Team 最新一次简报。

## 2. 为什么需要新模块

当前进展信息分散在多个位置：

- 各 Assignment 的状态和看板分栏；
- 各 Run 的 Human Resume Brief；
- Handoff 和 Integrator Review Event；
- Human Attention；
- Acceptance Contract 和 blocker。

这些信息能够审计工作过程，但人需要逐个查看才能回答以下问题：

1. 整体目标现在处于什么阶段？
2. 最近真正完成并被接受了什么？
3. 当前有哪些工作正在推进？
4. 有哪些 review、need-fix、风险或决策尚未收敛？
5. 下一步准备做什么？

现有 Run 级 Human Resume Brief 无法可靠回答这些问题，因为单个 Worker 只掌握自己的执行上下文，也不拥有跨 Assignment 的 accepted truth。Integrator 执行规划、review 和收敛判断，因此应成为 Team 级简报的维护者。

## 3. 与现有投影的边界

| 模块 | 范围 | 更新者 | 回答的问题 | 是否改变工作流状态 |
| --- | --- | --- | --- | --- |
| Human Resume Brief | 单个 Run | 执行 Agent | 这个 Run 当前做到哪里？ | 否 |
| Integrator Progress Brief | Team／整体目标 | Integrator | 整体目标当前进展如何？ | 否 |
| Human Attention | Team 下的 Attention／Intervention 投影 | Agent、Integrator 或 Intervention 流程 | 人现在或稍后是否需要看？ | 黄色/绿色不改变；红色沿用 Intervention 状态机 |
| Assignment Board | Team 下的 Assignment | 工作流状态派生 | 哪些任务正在执行、待 review 或需修复？ | 本身是只读投影 |
| Governance Board | Acceptance Contract | 合同状态和验证结果派生 | 目标验收是否满足约束？ | 本身是只读投影 |

Integrator 进展简报可以引用这些投影，但不复制或替代它们。简报中的风险或待处理项也不会自动创建 Human Attention；如果确实需要人的注意力，仍应显式进入 Attention 或 Intervention 流程。

## 4. 建议的业务流程

```mermaid
flowchart LR
    W["Workers"] -->|"Run 事件、Brief、Handoff"| L["Append-only Ledger"]
    L -->|"待 review、任务状态、合同状态"| I["Integrator"]
    I -->|"规划、review、收敛决策"| L
    I -->|"更新 Team 进展简报"| B["integrator_progress_brief_updated Event"]
    B --> P["该 Team 最新简报投影"]
    P --> UI["Team 看板顶部：进展简报"]
    L --> A["Human Attention"]
    A --> UI
```

关键原则：

1. Worker 继续维护自己的 Run Brief，不直接修改 Team 进展简报。
2. Integrator 根据跨 Assignment 的状态和已经完成的 review 更新 Team 进展简报。
3. 简报是人工阅读入口，不是 Agent 的执行恢复源，也不是 accepted truth 的替代品。
4. 每次更新追加一个 Event；历史可审计，但默认读取和界面只展示最新一次。

## 5. 简报内容

建议固定为一分钟可读的结构：

```json
{
  "schema_version": 1,
  "current_goal": "完成某项整体目标",
  "current_phase": "implementing",
  "overall_summary": "核心实现已完成，正在收敛 review 和验证结果。",
  "recent_progress": [
    "任务 A 已由 Integrator 接受",
    "任务 B 已进入验证阶段"
  ],
  "active_work": [
    "任务 C 正在修复 review 反馈"
  ],
  "pending_items": [
    "任务 D 等待 Integrator review"
  ],
  "decisions_and_risks": [
    "决定继续使用现有事件账本；当前风险是验证环境不稳定"
  ],
  "human_attention_summary": "当前无需人工介入",
  "next_steps": [
    "完成任务 C 修复并重新 review",
    "执行目标级验收"
  ],
  "context_refs": [
    "assignment-id-or-document-ref"
  ]
}
```

系统生成或保存以下元数据，不要求 Integrator 在正文中重复填写：

- `team_id`；
- `actor_id`；
- `updated_at`；
- `client_update_id`，用于幂等重试；
- `source_event_sequence`，说明简报覆盖到哪个 Ledger 位置；
- `latest_material_event_sequence`，用于判断简报是否落后于重要进展。

## 6. Integrator 的更新责任

不要求 Integrator 每发生一个底层 Event 就改简报。以下“整体状态发生实质变化”的节点必须更新：

1. Team／整体目标启动，或整体计划、阶段发生变化；
2. Integrator 完成一批 review，导致 accepted、rejected 或 needs-fix 结果发生变化；
3. 重要里程碑完成，或目标级验收状态发生变化；
4. 新增、解除或显著改变重要风险、blocker、人工决策；
5. 人工介入事项已经处理，整体执行方向随之改变；
6. Team 达成目标、暂停或结束；
7. Integrator 准备结束当前 turn，且本轮产生了上述实质变化。

建议将“业务动作 + 简报更新”放在同一个 Integrator 控制循环中。例如完成一批 review 后，控制循环不能只检查 review decision 是否写入，还应检查 Team Brief 是否覆盖到对应 Event sequence。

如果只有 heartbeat、重复读取或不影响整体判断的细节变化，不要求更新。

## 7. 新鲜度与缺失状态

简报新鲜度只需保持简单：

- `missing`：Team 尚无 Integrator 进展简报；
- `fresh`：简报覆盖了最新的整体实质变化；
- `stale`：简报之后已经出现新的重要 review、阶段、风险、Intervention resolution 或验收结果。

不建议仅因经过固定时间就判定 stale。时间可以作为提醒，但真正的过期依据应是简报之后出现了影响整体判断的重要 Event。

初版不需要上下文压缩 Worker，也不需要定时自动生成简报。系统可以预填当前状态或提示待更新，但 Integrator 必须对最终内容负责，避免把未 review 的 Worker 声明误写成整体已完成事实。

## 8. 存储与 API 方向

建议新增 Team 级事件类型：

```text
integrator_progress_brief_updated
```

写入要求：

- scope 为 `team_id`；
- `actor_role` 必须是 `integrator`；
- payload 使用固定 schema；
- 写入不修改 Team、Assignment、Run 或 Contract 状态；
- 使用 `client_update_id` 保证重试幂等；
- 读取时按 Event sequence 返回该 Team 最新一次记录。

建议的工具与读取接口：

```text
update_team_progress_brief(...)
get_team_progress_brief(team_id)

GET /api/teams/<team_id>/progress-brief
```

当前 `events` 表已经允许 `assignment_id` 和 `run_id` 为空，但通用 `_insert_event` 实现仍要求传入一个真实 Assignment 来推导 `workspace_id` 和 `team_id`。实现本功能时，应增加真正的 Team-scoped Event 写入路径，不能把简报伪装成某个 Assignment 的 Event。

初版无需新增长期物化表。即使以后为性能增加缓存，也只保留每个 Team 最新一次简报；缓存必须可删除并能从 Event Ledger 重建。

## 9. Team 看板建议

在 Team 看板顶部增加独立模块：

```text
Integrator 进展简报
更新时间 / 更新者 / Fresh 或 Stale

整体摘要
最近进展
当前工作与待处理项
决策与风险
下一步
```

显示顺序建议为：

1. Integrator 进展简报；
2. Human Attention；
3. Assignment／Governance 看板。

这样人先获得整体背景，再判断是否需要介入，最后按需进入任务和事件细节。

`stale` 只显示明显提示，不自动升级成红色 Human Attention。若简报长期未更新，可由 Controller 创建面向 Integrator 的 workflow exception 或 nudge；它不是面向人的紧急事项。

## 10. 实施验收标准

后续实现至少应满足：

1. Integrator 可以为 Team 写入结构固定的进展简报；
2. Agent 或 Human 角色不能直接写入 Team 进展简报；
3. 更新简报只追加 Event，不改变任何执行或验收状态；
4. 同一 `client_update_id` 重试不会产生重复记录；
5. API 和 Dashboard 默认只返回、显示最新一次简报；
6. Team 没有简报时明确显示 `missing`，而不是生成 Human Attention；
7. 重要状态变化发生后可以识别简报为 `stale`；
8. Team 看板能够同时清楚区分 Integrator 进展简报、Human Attention 和任务状态；
9. Integrator 控制循环在重要 review、阶段变化和目标结束后检查并更新简报；
10. 现有 Run 级 Human Resume Brief 的写入、读取和界面行为保持兼容。

## 11. 后续拆分建议

实现时可拆为四项：

1. Team Brief schema、Event 写入与最新投影；
2. MCP／HTTP API 与权限、幂等、新鲜度测试；
3. Team Dashboard 简报模块；
4. Integrator loop 的强制更新节点与遗漏检测。

其中第 4 项决定该模块能否在长任务中持续可信，不能只完成数据结构和界面展示。
