import inspect

import pytest
from pydantic import ValidationError

from cad_mcp import server as server
from cad_mcp.core.contracts import OutlineSpec


def test_all_tool_input_models_use_strict_base():
    input_models = [
        value
        for name, value in vars(server).items()
        if name.endswith("Input")
        and name != "ToolInput"
        and inspect.isclass(value)
        and issubclass(value, server.ToolInput)
    ]

    assert len(input_models) == 118
    assert all(model.model_config.get("extra") == "forbid" for model in input_models)
    assert all(model.model_config.get("allow_inf_nan") is False for model in input_models)


def test_unknown_tool_field_is_rejected():
    with pytest.raises(ValidationError, match="extra_forbidden"):
        server.NewDrawingInput.model_validate(
            {"filename": "plant.dxf", "filenmae": "typo.dxf"}
        )


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_tool_coordinate_is_rejected(value):
    with pytest.raises(ValidationError, match="finite_number"):
        server.DrawLineInput.model_validate(
            {"x1": value, "y1": 0, "x2": 10, "y2": 10}
        )


def test_non_finite_semantic_model_value_is_rejected():
    with pytest.raises(ValidationError, match="finite_number"):
        OutlineSpec(shape="circle", radius=float("inf"))


def test_aud037_039_040_042_043_model_boundaries():
    from cad_mcp.core.contracts import EnvironmentModel
    from cad_mcp.core.validation import validate_model
    from cad_mcp.core.compiler import compile_environment_model

    profile = dict(
        name="p", datum_elevation=0, horizontal_scale_denominator=1, vertical_scale_denominator=1
    )
    series = dict(id="F", series_type="water", points=[(0, 0), (1, 2)])
    model = EnvironmentModel(
        project_id="P",
        project_name="p",
        profiles=[
            dict(profile, id="P0", segment_ids=["missing"]),
            dict(profile, id="P1", series=[series]),
            dict(profile, id="P2", series=[series]),
        ],
        facilities=[
            dict(
                id="F",
                name="F",
                facility_type="t",
                outline=dict(shape="rectangle", length=4, width=5),
                components=[
                    dict(id=key, kind="channel", geometry=dict(points=[[1, 2], point]))
                    for key, point in [("short", [1]), ("text", ["bad", 1])]
                ],
            )
        ],
        annotations=[dict(id="N", view_id="B", anchor=(1, 1), annotation_type="text", text="T")],
        views=[
            dict(
                id="A",
                name="A",
                scale_denominator=1,
                view_type="plan",
                annotation_ids=["N"],
                profile_ids=["P1"],
            ),
            dict(
                id="B",
                name="B",
                scale_denominator=1,
                view_type="profile",
                profile_ids=["P0"],
                facility_ids=["F"],
            ),
        ],
    )
    issues = validate_model(model).issues
    assert any({"A", "B", "N"} <= set(i.semantic_ids) for i in issues)
    assert any("F" in i.semantic_ids and "DUPLICATE" in i.rule_id for i in issues)
    assert any("P0" in i.semantic_ids and "序列" in i.message for i in issues)
    assert len([i for i in issues if "不支持" in i.message]) >= 2
    for key in ("short", "text"):
        assert any(key in i.semantic_ids for i in issues)
    with pytest.raises(ValueError):
        compile_environment_model(model, ["A"])


def test_aud044_045_lookup_sort():
    from cad_mcp.core import validation
    from cad_mcp.core.contracts import EnvironmentModel, ScheduleDefinition
    from cad_mcp.engineering import schedules

    model = EnvironmentModel(
        project_id="p",
        project_name="p",
        network_systems=[
            dict(id=str(i), name=k, medium="water", attributes=dict(items=v, keys=k))
            for i, (k, v) in enumerate([("b", 2), ("c", 10), ("a", 2), ("d", None), ("e", 0)])
        ],
    )
    for read in (validation._get_path, schedules._get_path):
        assert read(model.network_systems[0], "attributes.items") == 2
        assert read(model.network_systems[0], "attributes.keys") == "b"
        assert read(model, "model_dump") is None
    schedule = ScheduleDefinition(
        id="s",
        source_type="network_system",
        origin=(0, 0),
        row_height=2,
        sort_by=["attributes.items", "attributes.keys"],
        columns=[dict(key="name", title="n", width=1)],
    )
    assert schedules.schedule_rows(model, schedule) == [[v] for v in "eabcd"]


def test_aud046_094_rules(monkeypatch):
    from cad_mcp.core import validation
    from cad_mcp.core.contracts import EnvironmentModel, RuleDefinition, ValidationIssue
    from unittest.mock import Mock

    model = EnvironmentModel(
        project_id="p", project_name="p", network_systems=[dict(id="n", name="water", medium="water")]
    )
    issue = ValidationIssue(
        severity="error", rule_id="NETWORK_ISOLATED_NODE", message="node", semantic_ids=["n"]
    )
    scan = Mock(return_value=[issue])
    monkeypatch.setattr(validation, "validate_network", scan)
    rules = [
        RuleDefinition(rule_id=level, target_type="project", operator="connectivity", severity=level)
        for level in ("info", "warning")
    ]
    for key, required in [("nodes", ["x"]), ("id", [{}])]:
        rules.insert(
            0,
            RuleDefinition(
                rule_id=key,
                target_type="project",
                operator="artifact_present",
                parameters=dict(collection="network_systems", type_field=key, required_types=required),
            ),
        )
    report = validation.validate_model(model, rules)
    scan.assert_called_once()
    assert len([i for i in report.issues if i.rule_id == "RULE_CONFIGURATION_INVALID"]) == 2
    assert {(i.rule_id, i.severity) for i in report.issues} >= {
        ("NETWORK_ISOLATED_NODE", "error"),
        ("info", "info"),
        ("warning", "warning"),
    }


@pytest.mark.parametrize("kind", ["elevation", "water_level"])
@pytest.mark.parametrize("decimals", [-1, True, False, 2.0, "oops", None, 0, 2, 1000, 1001])
def test_aud090_precision(decimals, kind):
    from cad_mcp.core.contracts import AnnotationSpec
    from cad_mcp.drawing.annotations import validate_annotation, format_annotation_text

    annotation = AnnotationSpec(
        id="n",
        view_id="v",
        annotation_type=kind,
        anchor=(1, 2),
        value=2,
        options={} if decimals is None else {"decimals": decimals},
    )
    if decimals is not None and (type(decimals) is not int or decimals < 0):
        issue, = validate_annotation(annotation)
        assert issue.rule_id == "ANNOTATION_PRECISION_INVALID"
        assert issue.semantic_ids == ["n"] and issue.location == annotation.anchor
    else:
        assert not validate_annotation(annotation)
        digits = 3 if decimals is None else decimals
        assert format_annotation_text(annotation) == "+2" + ("." + "0" * digits if digits else "")


def test_aud090_validation_does_not_render_arbitrary_precision(monkeypatch):
    from cad_mcp.core.contracts import AnnotationSpec
    from cad_mcp.drawing import annotations

    annotation = AnnotationSpec(id="precise", view_id="v", annotation_type="elevation",
                                anchor=(0, 0), value=1, options={"decimals": 10**12})
    monkeypatch.setattr(annotations, "format_annotation_text", lambda _: pytest.fail("rendered"))
    assert not annotations.validate_annotation(annotation)
