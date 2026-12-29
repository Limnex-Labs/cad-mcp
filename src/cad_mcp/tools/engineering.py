"""工程模型、规则和语义登记。"""

from pydantic import ConfigDict, Field, model_validator
from typing import Any, Dict, List, Literal, Optional
from cad_mcp.core.compiler import compile_environment_model
from cad_mcp.core.contracts import (
    CadOperation,
    EnvironmentModel,
    RuleDefinition,
    reject_excessive_nested_content,
)
from cad_mcp.core.registry import reconcile_plan
from cad_mcp.core.rules import RuleSet, load_rule_set
from cad_mcp.core.semantics import SemanticObject, model_objects, register_object, semantic_report
from cad_mcp.core.validation import validate_model
from cad_mcp.engineering.standards import (
    AnyDraftingProfile,
    load_drafting_profile,
    validate_against_drafting_profile,
)
from cad_mcp.service.registry import ToolInput, _tool
from cad_mcp.service.runtime import _fail, _get_backend, _ok, _settings
from cad_mcp.tools.editing import GetEntityPropertiesInput


_RULE_SETS: Dict[str, RuleSet] = {}
_DRAFTING_PROFILES: Dict[str, AnyDraftingProfile] = {}
_MAX_LOADED_CONFIGS = 64
_MAX_RESOLVED_RULES = 10_000


def _bounded_cache_put(cache: Dict[str, Any], key: str, value: Any) -> None:
    if key in cache:
        cache.pop(key)
    elif len(cache) >= _MAX_LOADED_CONFIGS:
        cache.pop(next(iter(cache)))
    cache[key] = value


def _resolved_rules(
    rule_set_ids: List[str],
    inline_rules: List[RuleDefinition],
) -> List[RuleDefinition]:
    missing = [rule_set_id for rule_set_id in rule_set_ids if rule_set_id not in _RULE_SETS]
    if missing:
        raise ValueError(
            "规则集尚未加载: " + ", ".join(missing)
            + "；请先调用 cad_load_environment_rule_set")
    resolved = [
        rule
        for rule_set_id in rule_set_ids
        for rule in _RULE_SETS[rule_set_id].rules
    ]
    resolved.extend(inline_rules)
    if len(resolved) > _MAX_RESOLVED_RULES:
        raise ValueError(
            f"合并后的规则数 {len(resolved)} 超过单次上限 {_MAX_RESOLVED_RULES}")
    return resolved


def _validate_inline_rule_complexity(rules: List[RuleDefinition]) -> None:
    reject_excessive_nested_content(
        [rule.model_dump(mode="python") for rule in rules]
    )


def _resolved_drafting_profile(profile_id: Optional[str]) -> Optional[AnyDraftingProfile]:
    if profile_id is None:
        return None
    if profile_id not in _DRAFTING_PROFILES:
        raise ValueError(
            f"制图标准配置尚未加载: {profile_id}；"
            "请先调用 cad_load_drafting_profile")
    return _DRAFTING_PROFILES[profile_id]


def _validate_environment(
    model: EnvironmentModel,
    rules: List[RuleDefinition],
    drafting_profile: Optional[AnyDraftingProfile],
):
    report = validate_model(model, rules)
    if drafting_profile is not None:
        report.issues.extend(validate_against_drafting_profile(model, drafting_profile))
        report.checked_counts["drafting_profiles"] = 1
        report.ok = not any(issue.severity == "error" for issue in report.issues)
    return report


# ================= 工具：环境工程语义模型 =================

class LoadDraftingProfileInput(ToolInput):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    path: str = Field(min_length=1, max_length=1000, description="待加载 UTF-8 JSON 文件的完整路径；以加载返回的绝对路径和哈希为准")


@_tool(
    name="cad_load_drafting_profile",
    annotations={"title": "加载外置制图标准配置", "readOnlyHint": True,
                 "destructiveHint": False, "idempotentHint": True,
                 "openWorldHint": False},
)
def cad_load_drafting_profile(params: LoadDraftingProfileInput) -> str:
    """加载兼容的 1.0 制图配置或严格的通用 DWT 2.0 配置。"""
    try:
        profile, evidence = load_drafting_profile(params.path)
        _bounded_cache_put(_DRAFTING_PROFILES, profile.profile_id, profile)
        return _ok({"ok": True, "profile_id": profile.profile_id,
                    "name": profile.name,
                    "schema_version": profile.schema_version, **evidence})
    except Exception as e:
        return _fail(e)


class ListDraftingProfilesInput(ToolInput):
    model_config = ConfigDict(extra="forbid")


@_tool(
    name="cad_list_drafting_profiles",
    annotations={"title": "列出已加载制图标准配置", "readOnlyHint": True,
                 "destructiveHint": False, "idempotentHint": True,
                 "openWorldHint": False},
)
def cad_list_drafting_profiles(params: ListDraftingProfilesInput) -> str:
    """列出当前进程可用的制图配置。"""
    del params
    return _ok({"ok": True, "profiles": [
        {"profile_id": item.profile_id, "name": item.name,
         "schema_version": item.schema_version,
         "standard_references": item.standard_references}
        for item in _DRAFTING_PROFILES.values()
    ]})

class LoadEnvironmentRuleSetInput(ToolInput):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    path: str = Field(min_length=1, max_length=1000, description="待加载 UTF-8 JSON 文件的完整路径；以加载返回的绝对路径和哈希为准")


@_tool(
    name="cad_load_environment_rule_set",
    annotations={"title": "加载外置环境工程规则集", "readOnlyHint": True,
                 "destructiveHint": False, "idempotentHint": True,
                 "openWorldHint": False},
)
def cad_load_environment_rule_set(params: LoadEnvironmentRuleSetInput) -> str:
    """只读加载 JSON 规则集；课程、地区和业主要求由配置提供，不写死进 MCP。"""
    try:
        rule_set, evidence = load_rule_set(params.path)
        _bounded_cache_put(_RULE_SETS, rule_set.rule_set_id, rule_set)
        return _ok({"ok": True, "rule_set_id": rule_set.rule_set_id,
                    "name": rule_set.name, **evidence})
    except Exception as e:
        return _fail(e)


class ListEnvironmentRuleSetsInput(ToolInput):
    model_config = ConfigDict(extra="forbid")


@_tool(
    name="cad_list_environment_rule_sets",
    annotations={"title": "列出已加载环境工程规则集", "readOnlyHint": True,
                 "destructiveHint": False, "idempotentHint": True,
                 "openWorldHint": False},
)
def cad_list_environment_rule_sets(params: ListEnvironmentRuleSetsInput) -> str:
    """列出当前进程已加载的外置规则集及其规则数量。"""
    del params
    return _ok({"ok": True, "rule_sets": [
        {"rule_set_id": item.rule_set_id, "name": item.name,
         "description": item.description, "rule_count": len(item.rules)}
        for item in _RULE_SETS.values()
    ]})

class ValidateEnvironmentModelInput(ToolInput):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    model: EnvironmentModel = Field(description="完整环境工程模型；必含项目标识、项目名称，通过稳定 ID 引用设施、网络、视图和表格")
    drafting_profile_id: Optional[str] = Field(default=None, description="已加载的制图配置 ID；null 时使用该工作流的默认配置")
    rule_set_ids: List[str] = Field(default_factory=list, max_length=64, description="本进程已加载的外部规则集 ID 列表；空列表不附加外部规则集")
    rules: List[RuleDefinition] = Field(default_factory=list, max_length=256, description="本次请求附加的声明式规则列表，不替代工程计算或规范判定")

    @model_validator(mode="after")
    def validate_inline_rules(self):
        _validate_inline_rule_complexity(self.rules)
        return self


@_tool(
    name="cad_validate_environment_model",
    annotations={"title": "检查环境工程语义模型", "readOnlyHint": True,
                 "destructiveHint": False, "idempotentHint": True,
                 "openWorldHint": False},
)
def cad_validate_environment_model(params: ValidateEnvironmentModelInput) -> str:
    """检查通用构筑物、网络、标高、视图、表格及外部声明式规则。"""
    try:
        profile = _resolved_drafting_profile(params.drafting_profile_id)
        report = _validate_environment(
            params.model,
            _resolved_rules(params.rule_set_ids, params.rules),
            profile,
        )
        return _ok(report.model_dump())
    except Exception as e:
        return _fail(e)


class PreviewEnvironmentDrawingInput(ToolInput):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    model: EnvironmentModel = Field(description="完整环境工程模型；必含项目标识、项目名称，通过稳定 ID 引用设施、网络、视图和表格")
    view_ids: Optional[List[str]] = Field(default=None, max_length=1_000, description="只处理这些视图 ID；null 表示处理模型声明的全部视图")
    include_schedules: bool = Field(default=True, description="是否将模型声明的表格编译进计划")
    include_operations: bool = Field(default=False, description="是否在预览结果中列出具体操作；不影响计划计算")
    operation_limit: int = Field(default=100, ge=1, le=2000, description="预览中最多返回的操作条数，不是正式绘制数量上限")
    drafting_profile_id: Optional[str] = Field(default=None, description="已加载的制图配置 ID；null 时使用该工作流的默认配置")
    rule_set_ids: List[str] = Field(default_factory=list, max_length=64, description="本进程已加载的外部规则集 ID 列表；空列表不附加外部规则集")
    rules: List[RuleDefinition] = Field(default_factory=list, max_length=256, description="本次请求附加的声明式规则列表，不替代工程计算或规范判定")

    @model_validator(mode="after")
    def validate_inline_rules(self):
        _validate_inline_rule_complexity(self.rules)
        return self


@_tool(
    name="cad_preview_environment_drawing",
    annotations={"title": "预检环境工程制图计划", "readOnlyHint": True,
                 "destructiveHint": False, "idempotentHint": True,
                 "openWorldHint": False},
)
def cad_preview_environment_drawing(params: PreviewEnvironmentDrawingInput) -> str:
    """只生成和校验操作计划，不写入 CAD。"""
    try:
        if params.view_ids == []:
            raise ValueError("view_ids 不能为空数组")
        profile = _resolved_drafting_profile(params.drafting_profile_id)
        report = _validate_environment(
            params.model,
            _resolved_rules(params.rule_set_ids, params.rules),
            profile,
        )
        if not report.ok:
            return _ok({"ok": False, "stage": "validation", "report": report.model_dump()})
        plan, _ = compile_environment_model(
            params.model, params.view_ids, params.include_schedules,
            drafting_profile=profile)
        payload: Dict[str, Any] = {
            "ok": True,
            "project_id": plan.project_id,
            "revision": plan.revision,
            "view_ids": plan.view_ids,
            "operation_count": len(plan.operations),
            "statistics": plan.statistics,
            "warnings": plan.warnings,
            "report": report.model_dump(),
        }
        if params.include_operations:
            payload["operations"] = [item.model_dump() for item in plan.operations[:params.operation_limit]]
            payload["operations_truncated"] = len(plan.operations) > params.operation_limit
        return _ok(payload)
    except Exception as e:
        return _fail(e)


class ApplyEnvironmentDrawingInput(ToolInput):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    model: EnvironmentModel = Field(description="完整环境工程模型；必含项目标识、项目名称，通过稳定 ID 引用设施、网络、视图和表格")
    view_ids: Optional[List[str]] = Field(default=None, max_length=1_000, description="只处理这些视图 ID；null 表示处理模型声明的全部视图")
    include_schedules: bool = Field(default=True, description="是否将模型声明的表格编译进计划")
    policy: Literal["create_only", "update_managed", "replace_scope"] = Field(default="update_managed", description="同步策略：create_only 仅创建，update_managed 更新受管且未被人工修改的对象，replace_scope 替换明确范围")
    dry_run: bool = Field(
        default=True,
        description="默认只返回差异；显式设为 false 才在一个后端事务中写入",
    )
    drafting_profile_id: Optional[str] = Field(default=None, description="已加载的制图配置 ID；null 时使用该工作流的默认配置")
    rule_set_ids: List[str] = Field(default_factory=list, max_length=64, description="本进程已加载的外部规则集 ID 列表；空列表不附加外部规则集")
    rules: List[RuleDefinition] = Field(default_factory=list, max_length=256, description="本次请求附加的声明式规则列表，不替代工程计算或规范判定")

    @model_validator(mode="after")
    def validate_inline_rules(self):
        _validate_inline_rule_complexity(self.rules)
        return self


def _operation_preview(operation: Optional[CadOperation]) -> Optional[Dict[str, Any]]:
    if operation is None:
        return None
    return {
        "kind": operation.kind,
        "semantic_id": operation.semantic_id,
        "view_id": operation.view_id,
        "role": operation.role,
    }


def _difference_preview(difference: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "create": [_operation_preview(operation)
                   for operation in difference["create"]],
        "replace": [{
            "operation": _operation_preview(item.get("operation")),
            "handles": list(item.get("handles", [])),
            "manual_change_overridden": bool(
                item.get("manual_change_overridden", False)),
        } for item in difference["replace"]],
        "conflict": [{
            "operation": _operation_preview(item.get("operation")),
            "handles": list(item.get("handles", [])),
            "reason": item.get("reason"),
        } for item in difference["conflict"]],
        "delete": [{
            "handle": record.handle,
            "project_id": record.project_id,
            "semantic_id": record.semantic_id,
            "view_id": record.view_id,
            "role": record.role,
        } for record in difference["delete"]],
    }


@_tool(
    name="cad_apply_environment_drawing",
    annotations={"title": "同步环境工程模型到 CAD", "readOnlyHint": False,
                 "destructiveHint": True, "idempotentHint": True,
                 "openWorldHint": False},
)
def cad_apply_environment_drawing(params: ApplyEnvironmentDrawingInput) -> str:
    """根据语义 ID 和 XData 增量同步；默认 dry_run，不覆盖无 XData 的手工对象。"""
    try:
        if params.view_ids == []:
            raise ValueError("view_ids 不能为空数组")
        profile = _resolved_drafting_profile(params.drafting_profile_id)
        report = _validate_environment(
            params.model,
            _resolved_rules(params.rule_set_ids, params.rules),
            profile,
        )
        if not report.ok:
            return _ok({"ok": False, "stage": "validation", "report": report.model_dump()})
        plan, _ = compile_environment_model(
            params.model, params.view_ids, params.include_schedules,
            drafting_profile=profile)
        backend = _get_backend()
        existing = backend.list_managed_entities()
        difference = reconcile_plan(plan, existing, params.policy)
        if params.dry_run:
            return _ok({
                "ok": True, "dry_run": True, "project_id": plan.project_id,
                "revision": plan.revision, "policy": params.policy,
                "difference": difference["statistics"],
                "can_apply": not difference["conflict"],
                "changes": _difference_preview(difference),
                "operation_count": len(plan.operations), "warnings": plan.warnings,
            })
        if _settings().semantic_policy == "strict":
            for obj in model_objects(params.model):
                register_object(backend, obj)
        result = backend.apply_operation_plan(plan, params.policy)
        return _ok({"ok": True, "dry_run": False, **result})
    except Exception as e:
        return _fail(e)


class RegisterSemanticObjectInput(ToolInput):
    object: SemanticObject = Field(description="待登记的真实工程对象；包含项目、对象编号、名称、类型和来源")


@_tool(name="cad_register_semantic_object", annotations={
    "title": "登记工程对象身份", "readOnlyHint": False,
    "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
def cad_register_semantic_object(params: RegisterSemanticObjectInput) -> str:
    """先登记对象的编号、名称、类型和来源；不同内容的同编号登记会被拒绝，不自动保存。"""
    try:
        created = register_object(_get_backend(), params.object)
        return _ok({"ok": True, "created": created, "object": params.object.model_dump()})
    except Exception as e:
        return _fail(e)


@_tool(name="cad_get_entity_semantics", annotations={
    "title": "读取图元工程含义", "readOnlyHint": True,
    "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
def cad_get_entity_semantics(params: GetEntityPropertiesInput) -> str:
    """读取登记的含义、来源、当前状态；不会根据形状猜测工程用途。"""
    try:
        return _ok({"ok": True, **semantic_report(_get_backend(), params.handle)})
    except Exception as e:
        return _fail(e)


class CheckSemanticsInput(ToolInput):
    pass


@_tool(name="cad_check_semantics", annotations={
    "title": "检查语义登记与人工修改", "readOnlyHint": True,
    "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
def cad_check_semantics(params: CheckSemanticsInput) -> str:
    """扫描模型与纸空间的未登记、失联、冲突、重复身份和已修改图元；只报告，不回补。"""
    try:
        return _ok({"ok": True, **semantic_report(_get_backend())})
    except Exception as e:
        return _fail(e)


class ListManagedEntitiesInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)


@_tool(
    name="cad_list_managed_entities",
    annotations={"title": "列出 MCP 管理的工程对象", "readOnlyHint": True,
                 "destructiveHint": False, "idempotentHint": True,
                 "openWorldHint": False},
)
def cad_list_managed_entities(params: ListManagedEntitiesInput) -> str:
    """列出当前图纸的受管实体、语义 ID、操作哈希及状态；只读，不自动修复。"""
    try:
        records = _get_backend().list_managed_entities()
        return _ok({"ok": True, "count": len(records),
                    "entities": [record.__dict__ for record in records]})
    except Exception as e:
        return _fail(e)
