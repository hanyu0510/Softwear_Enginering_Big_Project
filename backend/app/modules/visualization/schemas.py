from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class VisualizationStyle(StrEnum):
    PIXEL_AVATAR = 'PIXEL_AVATAR'
    OUTFIT_COLLAGE = 'OUTFIT_COLLAGE'
    REALISTIC_MODEL = 'REALISTIC_MODEL'


class CreateVisualization(BaseModel):
    model_config = ConfigDict(extra='forbid')
    recommendationId: str | None = Field(default=None, min_length=1, max_length=80)
    garmentIds: list[str] | None = Field(default=None, min_length=1, max_length=10)
    style: VisualizationStyle
    implementation: Literal['AI', 'COMPOSITION', 'HYBRID'] | None = None
    forceRegenerate: bool = False
    avatarReferenceFileId: str | None = Field(default=None, min_length=1, max_length=40)
    recommendationVersion: str | None = Field(default=None,min_length=1,max_length=80)
    modelConsistency: Literal['PROMPT','REFERENCE'] | None = None
    modelReferenceFileId: str | None = Field(default=None,min_length=1,max_length=40)
    # Optional foreground polygons for photographs with people/complex backgrounds.
    # Normalized 0..1 points; only cut pixels from the selected original, never redraw.
    subjectMasks: dict[str, list[tuple[float, float]]] = Field(default_factory=dict)

    @model_validator(mode='after')
    def validate_combination(self):
        if self.implementation is None:
            self.implementation='COMPOSITION' if self.style==VisualizationStyle.OUTFIT_COLLAGE else 'HYBRID'
        if not self.recommendationId and not self.garmentIds:
            raise ValueError('recommendationId 或 garmentIds 至少提供一个')
        if self.garmentIds is not None and len(set(self.garmentIds)) != len(self.garmentIds):
            raise ValueError('garmentIds 不能重复')
        if self.implementation == 'COMPOSITION' and self.style != VisualizationStyle.OUTFIT_COLLAGE:
            raise ValueError('仅拼贴类型支持 COMPOSITION')
        if self.implementation == 'HYBRID' and self.style == VisualizationStyle.OUTFIT_COLLAGE:
            raise ValueError('HYBRID 用于角色或真人模特类型')
        if self.avatarReferenceFileId and self.style != VisualizationStyle.PIXEL_AVATAR:
            raise ValueError('avatarReferenceFileId 仅用于像素风格')
        if (self.modelConsistency or self.modelReferenceFileId) and self.style!=VisualizationStyle.REALISTIC_MODEL:
            raise ValueError('modelConsistency/modelReferenceFileId 仅用于真人风格')
        if self.modelReferenceFileId and self.modelConsistency=='PROMPT':
            raise ValueError('PROMPT 模式不接收身份参考图')
        if len(self.subjectMasks) > 10:
            raise ValueError('subjectMasks 过多')
        for polygon in self.subjectMasks.values():
            if not 3 <= len(polygon) <= 100 or any(not 0 <= v <= 1 for point in polygon for v in point):
                raise ValueError('无效的前景多边形')
        return self
