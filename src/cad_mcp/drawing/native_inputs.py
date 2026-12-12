"""倒角、圆角和延伸的输入契约，不依赖 AutoCAD 运行环境。"""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


Number = Annotated[float, Field(allow_inf_nan=False, strict=True)]
Point = tuple[Number, Number, Number]
Handle = Annotated[str, Field(pattern=r"^[0-9]{1,40}$")]


class ChamferModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class ChamferPick(ChamferModel):
    handle: Handle = Field(description="模型空间实体的十进制句柄")
    point: Point = Field(description="WCS 毫米 [x,y,z]；在线上且位于要保留的一侧，用于确定方向或多段线线段")


class ChamferPair(ChamferModel):
    mode: Literal["pair"] = Field(default="pair", description="目标选择类别：pair 为两个拾取，polyline 为整条多段线")
    first: ChamferPick = Field(description="第一侧实体句柄及 WCS 拾取点，决定第一侧距离的含义")
    second: ChamferPick = Field(description="第二侧实体句柄及 WCS 拾取点，决定第二侧距离的含义")


class ChamferPolyline(ChamferModel):
    mode: Literal["polyline"] = Field(default="polyline", description="目标选择类别：pair 为两个拾取，polyline 为整条多段线")
    handle: Handle = Field(description="整体倒角的二维多段线十进制句柄")


Target = Annotated[ChamferPair | ChamferPolyline, Field(discriminator="mode")]


class ChamferRequest(ChamferModel):
    targets: list[Target] = Field(min_length=1, max_length=20, description="依次处理的对象组；整体倒角或两对象/同一多段线相邻直线段")
    method: Literal["distance", "angle"] = Field(default="distance", description="倒角尺寸方式：distance 为两侧距离，angle 为第一侧距离加角度")
    distance1: Number = Field(ge=0, description="第一侧倒角距离或角度方式的长度，毫米；距离方式双零表示尖角")
    distance2: Number | None = Field(default=None, ge=0, description="距离方式的第二侧距离；省略等于 distance1")
    angle: Number | None = Field(default=None, ge=0, lt=180, description="角度方式：相对第一侧的倒角角度，度；须小于所选夹角的补角")
    trim: bool = Field(default=True, strict=True, description="true 修剪/延伸原线；false 保留原线")
    dry_run: bool = Field(default=True, strict=True, description="默认零写入预览；false 执行并验证，不保存图纸")

    @model_validator(mode="after")
    def method_parameters(self):
        if self.method == "distance":
            if self.angle is not None:
                raise ValueError("距离方式不能同时指定 angle")
        elif self.distance2 is not None or self.angle is None:
            raise ValueError("角度方式必须指定 angle，且不能指定 distance2")
        elif (self.distance1 == 0) != (self.angle == 0):
            raise ValueError("角度方式长度和角度必须同时大于零，或同时为零以形成尖角")
        for target in self.targets:
            handles = ([target.handle] if target.mode == "polyline" else
                       [target.first.handle, target.second.handle])
            if any(int(h) <= 0 for h in handles):
                raise ValueError("句柄必须为正整数的十进制字符串")
        return self


class FilletInput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    mode: Literal["pair", "polyline"] = Field(default="pair", description="pair=两次拾取；polyline=整条二维多段线")
    handles: list[str] = Field(min_length=1, max_length=2, description="模型空间图元的十进制句柄；pair 两项，polyline 一项")
    pick_points: list[Point] | None = Field(default=None, min_length=2, max_length=2,
        description="pair 必填，与 handles 对应的 WCS [x,y,z] 拾取位置（mm）；决定保留侧或多段线线段")
    radius: Number = Field(ge=0, description="圆角半径，mm；0 为尖角连接或去除多段线圆角")
    trim: bool = Field(default=True, strict=True, description="是否修剪/延伸原图元到圆角端点")
    dry_run: bool = Field(default=True, strict=True, description="默认仅预检；false 才执行原生 FILLET，不自动保存")

    @field_validator("handles")
    @classmethod
    def decimal_handles(cls, values):
        if any(not re.fullmatch(r"[0-9]{1,40}", value) or int(value) <= 0 for value in values):
            raise ValueError("handles 必须是正整数的十进制字符串")
        return [str(int(value)) for value in values]

    @model_validator(mode="after")
    def selection(self):
        if self.mode == "pair":
            if len(self.handles) != 2 or self.pick_points is None:
                raise ValueError("pair 模式需要两个句柄和两个拾取位置")
            if self.handles[0] == self.handles[1] and self.pick_points[0] == self.pick_points[1]:
                raise ValueError("同一多段线必须拾取不同线段")
        elif len(self.handles) != 1 or self.pick_points is not None:
            raise ValueError("polyline 模式需要一个句柄，不传 pick_points")
        return self


def validate_request(subject_handle, boundary_handles, endpoint, extend_edges, dry_run):
    def handle(value):
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,40}", value) or int(value) <= 0:
            raise ValueError("句柄必须是正整数的十进制字符串")
        return str(int(value))

    subject = handle(subject_handle)
    if not isinstance(boundary_handles, list) or not 1 <= len(boundary_handles) <= 100:
        raise ValueError("boundary_handles 必须包含 1–100 个边界句柄")
    boundaries = [handle(item) for item in boundary_handles]
    if len(set(boundaries)) != len(boundaries) or subject in boundaries:
        raise ValueError("边界不能重复，也不能包含目标实体本身")
    if endpoint not in {"start", "end"}:
        raise ValueError("endpoint 必须是 start 或 end")
    if type(extend_edges) is not bool or type(dry_run) is not bool:
        raise ValueError("extend_edges 和 dry_run 必须是布尔值")
    return subject, boundaries
