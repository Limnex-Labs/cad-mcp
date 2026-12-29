# Proposal

## Why

基准 `9a77f0d5a3a6f47a80648ec3a63a8d9a50afebc3` 的 DXF 实测暴露了非原点变换错位、空范围扩大和预览偏差。静态审查另发现文档归属、并发发布与失败恢复风险，详见 [Issue #1 的首批 96 项证据](https://github.com/Limnex-Labs/cad-mcp/issues/1#issuecomment-8098186346) 和 [CI 补录的两项证据](https://github.com/Limnex-Labs/cad-mcp/issues/1#issuecomment-8099387841)。

## What Changes

- 将 97 项修复分成九项能力，每项以 AUD 编号关联独立验收场景和后续任务。
- 优先确保写入只影响已核实的对象，失败时区分未开始、已恢复、结果未知。保留合法工具调用及已存图纸。
- 仅交付规格供 Gate 1 盲审冻结。Owner 明确要求先不要合并，严禁合并。

|处置|P0-Critical|P1-High|P2-Medium|P3-Low|合计|
|---|---:|---:|---:|---:|---:|
|本轮纳入修复|0|44|49|4|97|
|待 Owner 裁决|0|0|0|0|0|
|仅记录暂不改|0|0|1|0|1|
|合计|0|44|50|4|98|

下列映射覆盖本轮纳入修复的 97 项。仅 AUD-041 暂缓。

## Capabilities

### New Capabilities

- `drawing-session`　文档绑定、保存和撤销（AUD-019、AUD-020、AUD-021、AUD-022、AUD-023、AUD-024、AUD-025、AUD-026、AUD-056、AUD-057）
- `drawing-publication`　模板和块库发布与恢复（AUD-027、AUD-028、AUD-029、AUD-030、AUD-031、AUD-032）
- `drawing-layers`　图层、布局和 DWT 预检（AUD-011、AUD-012、AUD-013、AUD-014、AUD-015、AUD-016、AUD-017、AUD-018、AUD-033、AUD-034、AUD-035、AUD-088、AUD-089）
- `drawing-geometry`　几何变换和批量编辑（AUD-001、AUD-002、AUD-003、AUD-004、AUD-005、AUD-006、AUD-007、AUD-008、AUD-009、AUD-010、AUD-054、AUD-055、AUD-077、AUD-095）
- `model-reconciliation`　工程对象归属和增量同步（AUD-036、AUD-037、AUD-038、AUD-039、AUD-040、AUD-042、AUD-043、AUD-050、AUD-051、AUD-052、AUD-053、AUD-086、AUD-087）
- `model-checks`　校核、规格比较和明细表（AUD-044、AUD-045、AUD-046、AUD-047、AUD-048、AUD-049、AUD-090、AUD-094）
- `worker-session`　进程隔离和诊断（AUD-058、AUD-059、AUD-060、AUD-061、AUD-062、AUD-063、AUD-064）
- `local-configuration`　本地配置及命令退出状态（AUD-065、AUD-066、AUD-067、AUD-068、AUD-069、AUD-070、AUD-071、AUD-096）
- `verification-tools`　安装、回归和手工验证入口（AUD-072、AUD-073、AUD-074、AUD-075、AUD-076、AUD-078、AUD-079、AUD-080、AUD-081、AUD-082、AUD-083、AUD-084、AUD-085、AUD-091、AUD-092、AUD-093、AUD-097、AUD-098）

### Modified Capabilities

无。仓库初始化时没有现有能力规格。

## Non-Goals

- 不处理文档，不顺手重构无关代码，不修改 `.github/workflows/**`。本 PR 不改业务源码、单测、脚本或运行配置。
- 仅记录暂不改的 AUD-041 涉及当前编译流程没有调用的纵断面派生助手，需先明确节点高程跳变的工程语义。

## Risk Level

Risk Level: High-Risk

Retry Count: 1

3 项高危边界均已获 Owner 正式裁决并纳入本轮规格。详见[Issue #1 裁决评论](https://github.com/Limnex-Labs/cad-mcp/issues/1#issuecomment-8108414894) 和 [PR #3 裁决评论](https://github.com/Limnex-Labs/cad-mcp/pull/3#issuecomment-8108415587)。Gate 3 仍须完整核验且严禁自动合并。

1. **Normal**　不改工作流、CI/CD、Actions 权限、Rulesets、CODEOWNERS 或安全策略。本地脚本仅修正原有流程的退出状态与隔离。
2. **High-Risk**　AUD-070 显式拒绝图纸或日志目录环境变量的空白覆盖并报错，避免落到当前工作目录。无认证、凭据、付费或公开外发接口变更。
3. **High-Risk**　DXF 与 AutoCAD 均按 AUD-005 保留镜像源并为副本绑定语义身份，按 AUD-009 在普通建块移除源实体后原位保留一个带语义身份的模型空间块参照。两项改变实体数量契约，保持 MCP 签名不变，无数据库迁移或不可逆删除。 依据[Issue #1 补充裁决](https://github.com/Limnex-Labs/cad-mcp/issues/1#issuecomment-8108798160) 和 [PR #3 补充裁决](https://github.com/Limnex-Labs/cad-mcp/pull/3#issuecomment-8108798763)，两项均兼容旧式省略绑定的调用。能从已登记的单源或全部源唯一确定归属时自动继承，为新副本或参照绑定独立身份。仅在归属无法唯一确定时写前拒绝并报错。
4. **Normal**　仅限本仓库和已有依赖。没有新增高权限依赖、系统级脚本或跨仓库改动。
5. **Normal**　纳入项收紧图纸归属、撤销和发布校验，不扩大权限。涉及原图或无法证明恢复时停止写入，若需扩大权限则另行裁决。

## Impact

后续改动涉及会话、文件发布、几何、工程编译、DWT、工具隔离、本地配置和验证脚本。对有歧义的输入和无法验证的写入，调用方将收到明确失败。原生 COM 行为待模拟及经授权的实机验收，本阶段未做实机写入。
