# Tasks

仅供 Gate 1 冻结后在实现分支执行。每项先按同号场景增加独立回归或复现，再实施最小修改并运行该项测试。路径相对仓库根目录，源码简写相对 `src/cad_mcp/`。同组测试文件省略重复的目录前缀。模拟异常用独立临时资源，未获得实机授权不接管 CAD。

## 1. 文档绑定、保存和撤销

验收依据为 [drawing-session](specs/drawing-session/spec.md)。优先在 tests/unit/test_lifecycle_safety.py、test_com_safety.py 中放置相应回归。

- [x] 1.1 AUD-019　`drawing/autocad.py`　有期望路径时必须正向证实同一路径。回归验证候选路径缺失或不同均不改旧绑定，仅完全匹配才提交。
- [x] 1.2 AUD-020　`drawing/acad_session.py`　原子切换文档、路径及所有权，并按对象身份确认清理目标。回归验证新建后打开已有图再清理不调用其 Close，新建失败保留旧状态。
- [x] 1.3 AUD-021　`drawing/acad_session.py`、`drawing/autocad.py`　遇未知写停止重发，仅认领可唯一证明由本次创建的对象。回归验证模拟计数失败、并发新增或写超时均不二次 Add、不误绑并报告未知。
- [x] 1.4 AUD-022　`drawing/acad_session.py`、`drawing/autocad.py`　最终候选须确认可写，失败只清理本次打开的对象并报告清理结果。回归验证只读、属性异常、恢复到只读候选均不替换原会话。
- [x] 1.5 AUD-023　`drawing/acad_session.py`、`drawing/autocad.py`　单独跟踪待首次保存状态，保留清理所有权。回归验证首次新图 SaveAs 一次，后续及已打开的副本用 Save，DXF 转 DWG 仍另存。
- [x] 1.6 AUD-024　`drawing/acad_session.py`　首次保存紧邻写入复查存在、占用和锁，冲突拒绝。回归验证新建后插入同名文件或锁，SaveAs 调用为零且文件字节不变。
- [x] 1.7 AUD-025　`drawing/acad_session.py`　两入口核实 FullName，已派发后无法证实时按未知写冻结。回归验证路径不符或读取失败均无成功响应、不提交新路径，后续写被拦截。
- [x] 1.8 AUD-026　`service/runtime.py`、`drawing/autocad.py`　前置只读校验，有写入的组须有可核实标记，禁止对空组发送 U。回归验证预检失败时 U 为零，模拟中途失败仅撤销当前组，失证冻结。
- [x] 1.9 AUD-056　`drawing/autocad.py`　绑定时读取原生活动层并同步会话缓存，不改模板。回归验证从层 A 的图切到层 B 的图后无层参数绘制落 B，未创建 A。
- [x] 1.10 AUD-057　`drawing/autocad.py`、`drawing/acad_session.py`　统一清除无效绑定并区分最后已知文件。回归验证重连仅有应用无文档时当前路径为空，旧所有权已清除。

## 2. 模板和块库发布与恢复

验收依据为 [drawing-publication](specs/drawing-publication/spec.md)。优先在 tests/unit/test_phase3_source_safety.py、test_dwt_acad_mock.py 中放置相应回归。

- [x] 2.1 AUD-027　`engineering/templates.py`　未授权覆盖用同目录排他发布原语。回归验证发布前竞争创建目标，复制失败且竞争内容不变。
- [x] 2.2 AUD-028　`drawing/autocad.py`　记录发布凭据，清理前复核本次发布身份。回归验证模拟复制抛文件已存在时不删除竞争文件，发布后被替换也不清理他人内容。
- [x] 2.3 AUD-029　`drawing/autocad.py`　只有确认成功或验证恢复后才清理备份。回归验证注入恢复失败，原内容备份保留并返回恢复线索及未核实状态。
- [x] 2.4 AUD-030　`dwt/autocad.py`　汇总清理结果并区分已发布文件和图纸状态。回归验证删除失败仍尝试其余清理，禁止全面报成功，报告文件落地及未确认状态。
- [x] 2.5 AUD-031　`dwt/autocad.py`　未授权覆盖须排他发布，授权时先核对目标快照。回归验证两个竞争窗口分别模拟均保留竞争方文件且不抛空值切片异常。
- [x] 2.6 AUD-032　`dwt/autocad.py`　使用独占备份并核验备份和恢复内容。回归验证预置错误同名备份并触发复核失败，原内容恢复或明确报告未恢复，不复制错误备份。

## 3. 图层、布局和 DWT 预检

验收依据为 [drawing-layers](specs/drawing-layers/spec.md)。优先在 tests/unit/test_dwt_dxf_management.py、test_dwt_acad_mock.py、test_dwt_profile_engine.py 中放置相应回归。

- [x] 3.1 AUD-011　`drawing/dxf_session.py`、`drawing/document.py`　首次发布前同步 CLAYER 和活动层。回归验证新图、列表、保存重开、无层参数绘制均使用 WALL。
- [x] 3.2 AUD-012　`dwt/dxf.py`　同步表头并读回核验。回归验证改名后内存、表头和重开均为 B，默认删除 B 被跳过。
- [x] 3.3 AUD-013　`drawing/document.py`、`dwt/dxf.py`　传播未核实状态并禁止据此删除。回归验证模拟引用读取或当前层读取失败时预览不报可删、执行不移除。
- [x] 3.4 AUD-014　`dwt/dxf.py`　迁移失败回滚并复查零引用后才移除。回归验证第二实体迁移失败时定义和两项原引用保留，成功时数量匹配。
- [x] 3.5 AUD-015　`dwt/dxf.py`、`dwt/autocad.py`、`tools/dwt.py`　两端预检大小写等价重名并整批拒绝。回归验证重复名称预览与正式均失败且初始层集合不变。
- [x] 3.6 AUD-016　`dwt/dxf.py`、`dwt/autocad.py`　预览和执行共用按序模拟的布局集合。回归验证两布局全选及重复名称的逐项预览与执行对应，始终留一张。
- [x] 3.7 AUD-017　`dwt/autocad.py`　无法核实内容时停止并报告。回归验证注入 Block.Count 失败后预览标明未知且正式零 Delete。
- [x] 3.8 AUD-018　`dwt/dxf.py`、`dwt/autocad.py`　仅在能确认内置视口身份时扣除。回归验证只有用户视口时不可按空布局删除，仅明确内置视口时可计零。
- [x] 3.9 AUD-033　`dwt/engine.py`　锁内插入后修剪并保留最新记录。回归验证连续 129 个不同计划后恰保留最新 128 个，重复登记不额外淘汰。
- [x] 3.10 AUD-034　`dwt/engine.py`、`dwt/autocad.py`　缺失关键计数生成阻断冲突。回归验证require_empty 时未知内容不生成可执行删除确认，已知空布局可正常预览。
- [x] 3.11 AUD-035　`dwt/engine.py`、`dwt/autocad.py`　模拟实际执行顺序并拒绝耗尽纸空间。回归验证仅两张布局均设 absent 时有阻断冲突且不能确认。
- [x] 3.12 AUD-088　`drawing/autocad.py`、`dwt/autocad.py`、`dwt/engine.py`　无法确认当前层则停止删除及迁移。回归验证模拟当前层未知时直接删除和 DWT 计划都不能写入，迁移调用为零。
- [x] 3.13 AUD-089　`dwt/contracts.py`、`dwt/engine.py`　对五类具名资源各自检查折叠重名。回归验证同类 A 与 a 在加载时失败并指出集合，跨类同名仍允许。

## 4. 几何变换和批量编辑

验收依据为 [drawing-geometry](specs/drawing-geometry/spec.md)。优先在 tests/unit/test_drawing_integrity.py、test_drawing_performance.py 中放置相应回归。

- [x] 4.1 AUD-001　`drawing/dxf_editing.py`　按行向量先减基点、旋转、再移回。回归验证该点变为 (10,6)，基点不动且反转恢复。
- [x] 4.2 AUD-002　`drawing/dxf_editing.py`　阵列复用按基点旋转的变换。回归验证三个副本依次落在 (10,6)、(9,5)、(10,4)，源不变。
- [x] 4.3 AUD-003　`drawing/dxf_editing.py`、`tools/editing.py`　仅精确整圈走闭合分支。回归验证三件在 359.999° 时覆盖两端，在 360° 时相隔 120°。
- [x] 4.4 AUD-004　`drawing/dxf_editing.py`　先移至轴局部坐标再反射并移回。回归验证像点为 (9,5)，斜轴上的两点均保持原位。
- [x] 4.5 AUD-006　`drawing/dxf_editing.py`　先准备全部副本，统一提交并核对总数，异常撤销本批。回归验证三种批操作第二源失败时返回失败且无新增，成功数等于计划数。
- [x] 4.6 AUD-007　`drawing/acad_editing.py`　在任何原生写调用前验证全部源。回归验证矩形、环形和线性复制的第二句柄缺失时均为零写入并指出该句柄。
- [x] 4.7 AUD-008　`drawing/autocad.py`　按原生实体身份校验全部源并去歧义后才允许建块。回归验证混入缺失或等价重复句柄时 Blocks.Add、CopyObjects、Delete 调用数均为零。
- [x] 4.8 AUD-010　`drawing/document.py`　限于可无损表达的 XY 平面，其他输入预检拒绝。回归验证XY 端点相接但 Z 不同的两条线原样保留并报错，平面圆弧连接保留凸度。
- [x] 4.9 AUD-054　`drawing/document.py`　预检主体与边界平面，无法保真则拒绝。回归验证异高程投影交叉不修改任何端点，普通 XY 修剪仍通过。
- [x] 4.10 AUD-055　`drawing/document.py`　不能完整保留宽度的输入在写前拒绝。回归验证带起止宽度的对象修剪失败且 xyseb 全量不变，零宽线照常处理。
- [x] 4.11 AUD-077　`tests/unit/test_drawing_performance.py`　在保留原点案例基础上增加非零基点和几何断言。回归验证LINE 与 CIRCLE 两类非零基点旋转均核对坐标、身份和无整图序列化。
- [x] 4.12 AUD-095　`drawing/document.py`　区分真实空图与范围不可核实。回归验证模拟一个不可求界实体时不返回空图零实体，真正空图保持原协议。
- [x] 4.13 AUD-005　`drawing/dxf_editing.py`、`drawing/acad_editing.py`、`core/semantics.py`　保留源并绑定唯一镜像副本。按场景交叉覆盖直连和 WebCodex、两端及两种策略，核对显式绑定、已登记单源自动继承、独立身份和偏置轴坐标，验证归属无法确定时的错误码与零写入、回读失败回滚和恢复不明时阻写。
- [x] 4.14 AUD-009　`drawing/document.py`、`drawing/autocad.py`、`core/semantics.py`　普通建块以带身份的原位参照替换源。按场景在各组合验证显式绑定、单源与同归属多源自动继承、缺失或冲突时的错误码与零写入、非零基点几何和参照数量。模拟删源、插入及绑定失败，直接比对操作前后的块定义表、模型空间参照、源及元数据、语义对象表。仅残留孤立块定义而顶层实体和语义对象表未变时断言回滚失败、EXECUTION_UNKNOWN 并阻写。复验注释性建块不变。

## 5. 工程对象归属和增量同步

验收依据为 [model-reconciliation](specs/model-reconciliation/spec.md)。优先在 tests/unit/test_registry_safety.py、test_semantic_enforcement.py、test_validation.py 中放置相应回归。

- [x] 5.1 AUD-036　`core/compiler.py`、`tools/engineering.py`、`core/registry.py`　区分 None 和空列表，显式空列表在编译前拒绝。回归验证预览和执行传空数组均失败且无变更，null 保持全部视图语义。
- [x] 5.2 AUD-037　`core/validation.py`、`core/compiler.py`、`drawing/annotations.py`　校验引用与声明一致并在编译前阻断。回归验证A 引用 B 的标注返回含双方 ID 的错误，无跨视图操作。
- [x] 5.3 AUD-038　`core/registry.py`　内部索引和去重使用结构化元组，不改已存数据。回归验证两组各自匹配，计划仅含前者时不替换后者。
- [x] 5.4 AUD-039　`core/contracts.py`、`core/semantics.py`、`core/compiler.py`　将所有序列纳入全局唯一性验证。回归验证同名序列跨断面或与设施重名均在验证期失败，异名通过。
- [x] 5.5 AUD-040　`engineering/profile.py`、`core/validation.py`　被选用的空序列纵断面报明确校验错误，避免推算数据。回归验证仅有管段无序列的被引用断面返回可定位错误，有合法序列则编译曲线。
- [x] 5.6 AUD-042　`core/contracts.py`、`core/compiler.py`、`core/validation.py`　对各视图类型校验其实际支持的引用集合。回归验证平面图引用纵断面、纵断面图引用设施均返回校验错误，合法组合保持输出。
- [x] 5.7 AUD-043　`engineering/facilities.py`　预检每点维数与数值有限性，按部件登记问题。回归验证短点、非数值点返回带部件 ID 的验证问题，其余问题仍可收集。
- [x] 5.8 AUD-050　`drawing/acad_metadata.py`　仅明确无应用数据才视为空，传输异常终止扫描。回归验证模拟中途 COM 读取失败后不返回完整列表也不执行计划。
- [x] 5.9 AUD-051　`drawing/dxf_metadata.py`、`drawing/acad_metadata.py`　标识损坏句柄并阻断同步，不输出原内容。回归验证混入一条损坏记录时报告该句柄，正式应用零写入，无 XData 手工图元仍允许。
- [x] 5.10 AUD-052　`drawing/acad_metadata.py`　读取各段凸度，无法完整取得时阻止自动覆盖，保留旧版比较通路。回归验证只改原生多段线凸度时须识别差异，读取失败不当作未修改，旧指纹不批量重写。
- [x] 5.11 AUD-053　`drawing/dxf_metadata.py`、`core/transactions.py`　复用含路径和修订的快照恢复。回归验证在执行更改修订后注入失败，文档名、版本、活动样式与图元均恢复。
- [x] 5.12 AUD-086　`drawing/dxf_metadata.py`　按样条类型读取拟合点、控制点、权重及节点向量。回归验证平移或修改任一控制点可识别变化，保存重开无编辑则保持稳定。
- [x] 5.13 AUD-087　`drawing/dxf_metadata.py`、`drawing/acad_metadata.py`　纳入实体明确指定的索引色和真彩色，并兼容旧数据。回归验证只改色后受管更新报告冲突，按层继承且未改动的线不误判。

## 6. 校核、规格比较和明细表

验收依据为 [model-checks](specs/model-checks/spec.md)。优先在 tests/unit/test_validation.py、test_block_audit.py 中放置相应回归。

- [x] 6.1 AUD-044　`core/validation.py`、`engineering/schedules.py`　优先字典键，模型仅查声明数据字段。回归验证items、keys 等同名键返回业务值，未声明路径保持缺失且不返回方法。
- [x] 6.2 AUD-045　`engineering/schedules.py`　用稳定类型排序并明确缺失值次序。回归验证数值按 0、2、10 排列，缺失置后，文本及多键排序稳定。
- [x] 6.3 AUD-046　`core/validation.py`　先验证可比较标量，报告规则配置错误。回归验证复合值产生 RULE_CONFIGURATION_INVALID，其他规则照常执行。
- [x] 6.4 AUD-047　`engineering/block_audit.py`　数组段仅接受零或无前导零的十进制非负索引。回归验证负号、加号、前导零和越界均无法验证，合法索引正常。
- [x] 6.5 AUD-048　`engineering/block_audit.py`　布尔与数值严格分型并递归处理列表比较。回归验证true 对 1 在等值、容差和区间中均不能通过，布尔同值可等。
- [x] 6.6 AUD-049　`engineering/block_audit.py`　集合分支限制两侧为数组并分离文本包含。回归验证乱序数组按重数判定，字符串对乱序比较及列表对字符串包含均无法验证。
- [x] 6.7 AUD-090　`drawing/annotations.py`、`core/contracts.py`　精度预检并将错误定位到标注。回归验证负数、非数值精度给出验证问题，默认三位和合法自定义精度正常。
- [x] 6.8 AUD-094　`core/validation.py`、`engineering/network.py`　单次验证按网络复用只读结果，复制后附加规则标识。回归验证多条规则下每个网络只扫描一次，基础问题及各规则独立保留各自严重度。

## 7. 进程隔离和诊断

验收依据为 [worker-session](specs/worker-session/spec.md)。优先在 tests/integration/test_process_isolation.py、tests/unit/test_runtime_contract.py 中放置相应回归。

- [x] 7.1 AUD-058　`core/isolation.py`　恢复阶段核实绝对请求和实际绑定路径，保持正常开图行为。回归验证读故障后裸名或回读与请求不同不能恢复，绝对路径打开并核实才解除重绑，未知写保持冻结。
- [x] 7.2 AUD-059　`core/isolation.py`　关闭先标止，再以单一所有者有界停止并拒绝新派发。回归验证用屏障交错启动、发送与关闭，进程仅回收一次且无残留线程，已发写按未知处理。
- [x] 7.3 AUD-060　`core/isolation.py`　派发前独立处理 JSON 与编码错误。回归验证给定不可编码参数，返回参数错误且 PID、代次、图纸及待写状态不变。
- [x] 7.4 AUD-061　`core/isolation.py`　对存在的字段严格校验布尔值后原子接收。回归验证异常类型拒绝整份状态，已派发写进入未知，兼容缺省字段。
- [x] 7.5 AUD-062　`core/isolation.py`、`tools/editing.py`　装配时传入当前策略，快捷与正常结果对齐。回归验证两策略下首次、繁忙及空闲健康查询均给出相同策略且快捷路径不接触 COM。
- [x] 7.6 AUD-063　`core/runtime.py`、`server.py`、`worker.py`　按进程角色隔离并采用有界轮转和清理。回归验证双进程在轮转阈值附近写日志均无共享重命名错误，最新标记可查，连续重启后文件总量受限。
- [x] 7.7 AUD-064　`core/runtime.py`　用安全的字段路径、错误类型和提示构造校验错误消息，保留既有错误结构。回归验证传入无敏感性的哨兵字符串，完整响应与日志均不出现哨兵且仍含字段和请求编号。

## 8. 本地配置及命令退出状态

验收依据为 [local-configuration](specs/local-configuration/spec.md)。优先在 tests/unit/test_config.py、test_cli.py 中放置相应回归。

- [x] 8.1 AUD-065　`__main__.py`、`cli.py`　以 SystemExit 传递返回值。回归验证非法预设和配置错误均退出 2，合法 config path 退出 0。
- [x] 8.2 AUD-066　`config.py`　按最终 UTF-8 字节数在发布前拒绝超限。回归验证边界内多字节值可重读，超限报配置错误且原文件不变。
- [x] 8.3 AUD-067　`config.py`　每次独占创建同目录唯一临时文件。回归验证两个线程交错保存后始终是完整单份 JSON 且无彼此清理。
- [x] 8.4 AUD-068　`config.py`　对目标文件跨进程序列化整个读改写或显式报告冲突。回归验证并发改不同键后保留双方成功变更，冲突不得报双成功。
- [x] 8.5 AUD-069　`config.py`、`cli.py`　边界包装 I/O 失败，清理异常保留主错误。回归验证模拟 stat、写入、替换失败分别退出 2 且不输出堆栈。
- [x] 8.6 AUD-071　`config/cad-mcp.config.schema.json`、`config.py`　给两个路径增加至少一处非空白约束。回归验证纯空白在 schema 和运行时均被拒绝，含中文及内部空格的路径通过。
- [x] 8.7 AUD-096　`config.py`　写入与读取共用非空字符串检查。回归验证非字符串写入失败且不创建目标，合法字符串可原样重读。
- [x] 8.8 AUD-070　`config.py`、`core/runtime.py`　配置加载和独立日志初始化共用空白覆盖检查。逐变量回归未设置、空串、纯空白及合法覆盖，断言错误含变量名且未在当前目录读写图纸或日志。

## 9. 安装、回归和手工验证入口

验收依据为 [verification-tools](specs/verification-tools/spec.md)。优先在 tests/unit/test_package_layout.py、tests/integration/ 所涉模块及脚本子进程测试 中放置相应回归。

- [x] 9.1 AUD-072　`scripts/install.ps1`　逐项筛选市场并单独验证响应结构。回归验证空数组执行一次添加，已存在跳过，异常结构明确失败。
- [x] 9.2 AUD-073　`scripts/install.ps1`　对每个外部命令立即检查退出码再解析。回归验证模拟各步骤非零退出均停止后续调用，不能输出完成。
- [x] 9.3 AUD-074　`scripts/verify.ps1`　显式检查同步、测试、构建的退出码并保留 finally。回归验证任一步失败即非零退出，后续业务步骤未执行且环境还原。
- [x] 9.4 AUD-075　`tests/conftest.py`　在测试进程初始化隔离配置和目录，实机测试保留独立显式门控。回归验证预置非默认工具集及无效用户配置后离线测试仍走隔离 DXF，原目录无写入。
- [x] 9.5 AUD-076　实机集成模块（见清单 12 个文件）　将门控移到依赖原生后端的导入之前。回归验证无 COM 且未启用实机时列出的 12 个模块可收集并跳过，已授权的 Windows 场景仍可运行。
- [x] 9.6 AUD-078　`tools/manual/smoke_stdio.py`　为子进程指定全量预设。回归验证父进程为 review 和 webcodex 时仍检查全量且不改父环境。
- [x] 9.7 AUD-079　`tools/manual/smoke_stdio.py`　并行排空错误流并设置整体超时。回归验证模拟大量标准错误及无响应时，30 秒内终止并返回非零。
- [x] 9.8 AUD-080　`tools/manual/smoke_stdio.py`　优先正常 EOF 后有界等待，必要时终止再回收并关闭流。回归验证成功、异常及超时路径均有退出码并关闭三个流。
- [x] 9.9 AUD-081　`tools/manual/smoke_cad.py`　导入前固定隔离 DXF 和显式测试策略并校验响应。回归验证默认宿主配置下不连接 AutoCAD，失败报告原始阶段且无 KeyError。
- [x] 9.10 AUD-082　`tools/manual/smoke_acad.py`　显式构造合规测试身份，独立 finally 核实并清理自建图。回归验证模拟绘制失败后仅关闭已确认测试图并报告失败。
- [x] 9.11 AUD-083　`tools/manual/diagnose_native_extend.py`　改用不可优化掉的显式检查，归属不明禁止操作与关闭。回归验证普通和优化解释器下多候选、非空或撤销失败均不发送绘制命令且不误报恢复。
- [x] 9.12 AUD-084　`tools/manual/smoke_cad.py`　存在时拒写或生成唯一名称。回归验证临时目录预置同名文件，运行后原内容不变且明确报告路径。
- [x] 9.13 AUD-085　`tools/manual/smoke_cad.py`、`tools/manual/smoke_new_capabilities.py`、`tools/manual/smoke_acad_new_capabilities.py`　入口内创建独立运行目录，仅清理本次拥有的内容。回归验证导入无目录删除，两次并发运行的目录互异且旧哨兵文件保留。
- [x] 9.14 AUD-091　`tests/unit/test_health.py`　把原生依赖隔离到对应测试，保留实际断言。回归验证无 COM 时可收集执行两项 DXF 健康测试，原生项按依赖门控。
- [x] 9.15 AUD-092　`tools/manual/smoke_new_capabilities.py`　局部固定 DXF 和全量工具集。回归验证父环境为 layout 时仍验证全量工具且无原生连接。
- [x] 9.16 AUD-093　`tools/manual/smoke_stdio.py`　按请求号接收并验证结果结构、服务名和错误。回归验证夹杂通知不误判，握手错误或结果缺失时非零退出且不打印握手通过。
- [x] 9.17 AUD-097　移除 `pyproject.toml` 中固定的 basetemp，保留其他 pytest 设置。干净副本并发运行两个 portable 子集，核对各自的 9 项基准用例均通过且临时目录互相独立。
- [x] 9.18 AUD-098　在 `tools/generate_tool_reference.py` 的只读检查和 `tests/unit/test_documentation.py` 中共用限定范围的比较逻辑。在四个支持版本上按同号场景做正反例测试，核对未改生成内容和文档。

## 10. 联合验收

- [x] 10.1 在隔离环境运行 `uv run --locked pytest -m "not acad"` 和 `./scripts/quality.ps1`，记录解释器、通过数、跳过项、失败项及退出码，任何回归均不得标为通过。
- [x] 10.2 在无 COM 环境运行 DXF portable、toolsets、package_layout 和健康测试的 DXF 子集，核对不加载原生依赖。运行 `uv build --wheel`，用隔离环境验证模块命令和已安装入口的退出码一致。
- [x] 10.3 回归直连和 webcodex 下的严格与兼容策略，比较工具清单、参数结构及错误信封。确认无工具增删或破坏性协议变化。
- [ ] 10.4 获授权后仅在隔离测试图运行受影响的 acad 用例，记录原文档列表、当前层、几何和写入前后证据。条件不具备时保留待验，不以模拟结果勾选实机验收。
- [x] 10.5 执行 `openspec validate cad-mcp-code-audit --strict --json`，逐项关联 97 个编号与测试证据，核对仅实现纳入项且未改文档和工作流。

## Workflow follow-up

- Gate 3 完整核验三项裁决及回归证据。独立验收与归档依调度另行进行。严禁自动合并，禁止合并 Spec PR 和 Code PR。
