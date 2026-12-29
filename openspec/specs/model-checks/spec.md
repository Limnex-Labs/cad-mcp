# model-checks Specification

## Purpose

让规则、明细表和块规格审计对同一输入给出一致、可解释的结果。类型不兼容、字段缺失或单条规则配置错误时，其他独立检查仍应可用。

## Requirements

### Requirement: AUD-044 字段解析
系统 SHALL 优先读取映射中的业务键。

#### Scenario: 字段解析的验收
- **WHEN** 规则和表格读取含 items、keys 及未声明路径的嵌套数据
- **THEN** items、keys 等同名键返回业务值，未声明路径保持缺失且不返回方法。

### Requirement: AUD-045 数值排序
系统 SHALL 按字段类型稳定排序。

#### Scenario: 数值排序的验收
- **WHEN** 记录含 10、2、0、缺失值以及相同主键的不同次键
- **THEN** 数值按 0、2、10 排列，缺失置后，文本及多键排序稳定。

### Requirement: AUD-046 集合校核
系统 SHALL 对无法比较的复合类型报告规则配置错误。

#### Scenario: 集合校核的验收
- **WHEN** 成果规则的类型字段返回列表或必需类型中包含字典
- **THEN** 复合值产生 RULE_CONFIGURATION_INVALID，其他规则照常执行。

### Requirement: AUD-047 数组定位
系统 SHALL 只接受标准无符号数组索引。

#### Scenario: 数组定位的验收
- **WHEN** 以 /-1、/+1、/01、/2、/1 访问两元素数组
- **THEN** 负号、加号、前导零和越界均无法验证，合法索引正常。

### Requirement: AUD-048 布尔分型
系统 SHALL 在等值、容差和区间比较时区分布尔与数值。

#### Scenario: 布尔分型的验收
- **WHEN** 以 true 对照 1，并以两个相同的布尔值作对照
- **THEN** true 对 1 在等值、容差和区间中均不能通过，布尔同值可等。

### Requirement: AUD-049 集合类型
系统 SHALL 显式区分数组与文本比较。

#### Scenario: 集合类型的验收
- **WHEN** 对 ab 与 ba 做乱序比较，并对列表请求字符串包含检查
- **THEN** 乱序数组按重数判定，字符串对乱序比较及列表对字符串包含均无法验证。

### Requirement: AUD-090 标注精度
系统 SHALL 将无效高程精度定位到具体标注。

#### Scenario: 标注精度的验收
- **WHEN** 精度为负、非数值、缺省或指定为两位
- **THEN** 负数、非数值精度给出验证问题，默认三位和合法自定义精度正常。

### Requirement: AUD-094 网络校核复用
系统 SHALL 保持重复规则的独立结果且限制重复扫描。

#### Scenario: 网络校核复用的验收
- **WHEN** 同一网络同时配置多条不同严重度的连通和坡度规则
- **THEN** 多条规则下每个网络只扫描一次，基础问题及各规则独立保留各自严重度。
