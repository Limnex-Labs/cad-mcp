# Spec Delta

## Purpose

使安装、离线回归和手工诊断在不同宿主环境下都能够可靠暴露失败。实机操作只使用明确授权的测试图，并且不清理已有文件或其他运行的产物。

## ADDED Requirements

### Requirement: AUD-072 空市场登记
系统 SHALL 兼容无已登记市场的首次安装。

#### Scenario: 空市场登记的验收
- **WHEN** 市场查询分别返回空数组、已登记项或格式错误的数据
- **THEN** 空数组执行一次添加，已存在跳过，异常结构明确失败。

### Requirement: AUD-073 安装失败传播
系统 SHALL 在支持的 PowerShell 版本中检查外部命令是否成功。

#### Scenario: 安装失败传播的验收
- **WHEN** 安装、登记、插件查询和配置查询任一外部步骤失败
- **THEN** 模拟各步骤非零退出均停止后续调用，不能输出完成。

### Requirement: AUD-074 验收失败传播
系统 SHALL 在首个失败步骤退出本地验收。

#### Scenario: 验收失败传播的验收
- **WHEN** 同步、测试和构建分别返回非零
- **THEN** 任一步失败即非零退出，后续业务步骤未执行且环境还原。

### Requirement: AUD-075 离线环境
系统 SHALL 隔离用户模式、配置和目录。

#### Scenario: 离线环境的验收
- **WHEN** 用户设置原生模式、受限预设和不可用配置后运行离线测试
- **THEN** 预置非默认工具集及无效用户配置后离线测试仍走隔离 DXF，原目录无写入。

### Requirement: AUD-076 实机收集门控
系统 SHALL 未启用实机时在加载 COM 前跳过实机用例。

#### Scenario: 实机收集门控的验收
- **WHEN** 没有 COM 且未授权时收集 Issue 中列出的实机集成模块
- **THEN** 无 COM 且未启用实机时列出的 12 个模块可收集并跳过，已授权的 Windows 场景仍可运行。

### Requirement: AUD-078 全量预设
系统 SHALL 在 stdio 全量冒烟中显式选择完整工具集。

#### Scenario: 全量预设的验收
- **WHEN** 宿主选择 review 或 webcodex 后启动冒烟
- **THEN** 父进程为 review 和 webcodex 时仍检查全量且不改父环境。

### Requirement: AUD-079 通信时限
系统 SHALL 持续消费错误流并限制等待。

#### Scenario: 通信时限的验收
- **WHEN** 服务写入大量错误或一直不回复
- **THEN** 模拟大量标准错误及无响应时，30 秒内终止并返回非零。

### Requirement: AUD-080 进程回收
系统 SHALL 结束测试子进程并释放全部管道。

#### Scenario: 进程回收的验收
- **WHEN** 通信正常完成、解析失败或超时
- **THEN** 成功、异常及超时路径均有退出码并关闭三个流。

### Requirement: AUD-081 DXF 冒烟
系统 SHALL 在隔离的兼容策略下执行 DXF 冒烟。

#### Scenario: DXF 冒烟的验收
- **WHEN** 宿主使用原生模式和严格语义策略，或模拟工具返回失败
- **THEN** 默认宿主配置下不连接 AutoCAD，失败报告原始阶段且无 KeyError。

### Requirement: AUD-082 原生冒烟
系统 SHALL 保证失败后仍能限定清理范围。

#### Scenario: 原生冒烟的验收
- **WHEN** 在授权测试图新建成功后模拟绘制失败
- **THEN** 模拟绘制失败后仅关闭已确认测试图并报告失败。

### Requirement: AUD-083 诊断不可跳过
系统 SHALL 在普通及优化解释器中执行同样的写入保护。

#### Scenario: 诊断不可跳过的验收
- **WHEN** 候选文档不唯一、图纸非空或无法开启撤销组
- **THEN** 普通和优化解释器下多候选、非空或撤销失败均不发送绘制命令且不误报恢复。

### Requirement: AUD-084 示例文件保护
系统 SHALL 不删除既有同名示例。

#### Scenario: 示例文件保护的验收
- **WHEN** 启用示例导出并预置同名用户文件
- **THEN** 临时目录预置同名文件，运行后原内容不变且明确报告路径。

### Requirement: AUD-085 独立运行目录
系统 SHALL 避免导入或并发运行清空共享目录。

#### Scenario: 独立运行目录的验收
- **WHEN** 导入对应三个脚本，再分别启动两个并发实例
- **THEN** 导入无目录删除，两次并发运行的目录互异且旧哨兵文件保留。

### Requirement: AUD-091 制图能力冒烟
系统 SHALL 验证全量服务注册而不受宿主预设影响。

#### Scenario: 制图能力冒烟的验收
- **WHEN** 宿主选择 layout 后运行新制图能力检查
- **THEN** 无 COM 时可收集执行两项 DXF 健康测试，原生项按依赖门控。

### Requirement: AUD-092 可移植健康检查
系统 SHALL 允许无 COM 环境单独验证 DXF 健康接口。

#### Scenario: 可移植健康检查的验收
- **WHEN** 在没有原生依赖的环境中收集健康测试
- **THEN** 父环境为 layout 时仍验证全量工具且无原生连接。

### Requirement: AUD-093 握手响应
系统 SHALL 核实请求标识及响应结果后才报告成功。

#### Scenario: 握手响应的验收
- **WHEN** 服务在应答前发送通知、返回握手错误或省略必需结果
- **THEN** 夹杂通知不误判，握手错误或结果缺失时非零退出且不打印握手通过。
