from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Category(StrEnum):
    tops = "tops"
    bottoms = "bottoms"
    outerwear = "outerwear"
    dress = "dress"
    shoes = "shoes"
    bag = "bag"
    accessory = "accessory"
    other = "other"


class Season(StrEnum):
    spring = "spring"
    summer = "summer"
    autumn = "autumn"
    winter = "winter"


class Style(StrEnum):
    minimal = "minimal"
    street = "street"
    sweet = "sweet"
    formal = "formal"
    casual = "casual"
    vintage = "vintage"
    sporty = "sporty"


class Occasion(StrEnum):
    commute = "commute"
    date = "date"
    travel = "travel"
    casual = "casual"
    formal = "formal"
    party = "party"
    sport = "sport"


class Visibility(StrEnum):
    private = "private"
    public = "public"


class OutfitSource(StrEnum):
    manual = "manual"
    recommendation = "recommendation"
    try_on = "try_on"


class ItemFields(BaseModel):
    model_config = ConfigDict(populate_by_name=True, use_enum_values=True)

    name: str = Field(min_length=1, max_length=120)
    category: Category | None = None
    color: str | None = Field(default=None, min_length=1, max_length=32)
    colors: list[str] = Field(default_factory=list, max_length=8)
    warmth: int | None = Field(default=None, ge=1, le=5)
    material: str | None = Field(default=None, max_length=80)
    pattern: str | None = Field(default=None, max_length=80)
    season: list[Season] = Field(default_factory=list, max_length=4)
    style: list[Style] = Field(default_factory=list, max_length=7)
    occasion: list[Occasion] = Field(default_factory=list, max_length=7)
    visibility: Visibility = Visibility.private

    @field_validator("name", "color", "material", "pattern")
    @classmethod
    def strip_text(cls, value):
        return value.strip() if isinstance(value, str) else value


class ItemCreate(ItemFields):
    image_file_id: str = Field(alias="imageFileId", min_length=1, max_length=40)
    verify_status: Literal['confirmed', 'pending'] = Field(default='confirmed', alias='verifyStatus')


class ItemPatch(BaseModel):
    model_config = ConfigDict(populate_by_name=True, use_enum_values=True)

    name: str | None = Field(default=None, min_length=1, max_length=120)
    category: Category | None = None
    color: str | None = Field(default=None, min_length=1, max_length=32)
    colors: list[str] | None = Field(default=None, max_length=8)
    warmth: int | None = Field(default=None, ge=1, le=5)
    material: str | None = Field(default=None, max_length=80)
    pattern: str | None = Field(default=None, max_length=80)
    season: list[Season] | None = Field(default=None, max_length=4)
    style: list[Style] | None = Field(default=None, max_length=7)
    occasion: list[Occasion] | None = Field(default=None, max_length=7)
    visibility: Visibility | None = None
    is_favorite: bool | None = None

    @field_validator("name", "color", "material", "pattern")
    @classmethod
    def strip_text(cls, value):
        return value.strip() if isinstance(value, str) else value


class RecognizeRequest(BaseModel):
    image_file_id: str = Field(alias="imageFileId", min_length=1, max_length=40)

    model_config = ConfigDict(populate_by_name=True)


class ReplaceImageRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    image_file_id: str = Field(alias="imageFileId", min_length=1, max_length=40)


class BatchPatchEntry(ItemPatch):
    model_config = ConfigDict(populate_by_name=True, use_enum_values=True)

    item_id: str = Field(alias="itemId", min_length=1, max_length=40)


class BatchPatchRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    items: list[BatchPatchEntry] = Field(min_length=1, max_length=100)


class DuplicatePairRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    keep_item_id: str = Field(alias="keepItemId", min_length=1, max_length=40)
    remove_item_id: str = Field(alias="removeItemId", min_length=1, max_length=40)

    @field_validator("remove_item_id")
    @classmethod
    def different_items(cls, value, info):
        if value == info.data.get("keep_item_id"):
            raise ValueError("两件衣物不能相同")
        return value


class DuplicateIgnoreRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    left_item_id: str = Field(alias="leftItemId", min_length=1, max_length=40)
    right_item_id: str = Field(alias="rightItemId", min_length=1, max_length=40)

    @field_validator("right_item_id")
    @classmethod
    def different_pair(cls, value, info):
        if value == info.data.get("left_item_id"):
            raise ValueError("两件衣物不能相同")
        return value


class OrphanCleanupRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    file_ids: list[str] = Field(alias="fileIds", min_length=1, max_length=100)

    @field_validator("file_ids")
    @classmethod
    def unique_files(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("fileIds 不能重复")
        return value


class ImageSearchRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    item_id: str | None = Field(default=None, alias="itemId", max_length=40)
    image_file_id: str | None = Field(default=None, alias="imageFileId", max_length=40)
    limit: int = Field(default=10, ge=1, le=50)

    @model_validator(mode="after")
    def exactly_one_reference(self):
        if bool(self.image_file_id) == bool(self.item_id):
            raise ValueError("itemId 和 imageFileId 必须且只能填写一个")
        return self


class BatchRecognizeRequest(RecognizeRequest):
    pass


class BatchCandidateConfirm(BaseModel):
    model_config = ConfigDict(populate_by_name=True, use_enum_values=True)

    candidate_id: str = Field(alias="candidateId", min_length=1, max_length=48)
    selected: bool = True
    name: str = Field(min_length=1, max_length=120)
    category: Category | None = None
    color: str | None = Field(default=None, max_length=32)
    colors: list[str] = Field(default_factory=list, max_length=8)
    warmth: int | None = Field(default=None, ge=1, le=5)
    material: str | None = Field(default=None, max_length=80)
    pattern: str | None = Field(default=None, max_length=80)
    season: list[Season] = Field(default_factory=list, max_length=4)
    style: list[Style] = Field(default_factory=list, max_length=7)
    occasion: list[Occasion] = Field(default_factory=list, max_length=7)
    visibility: Visibility = Visibility.private


class BatchConfirmRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    candidates: list[BatchCandidateConfirm] = Field(min_length=1, max_length=8)


class WishCreate(BaseModel):
    source_item_id: str = Field(min_length=1, max_length=40)


class SavedOutfitCreate(BaseModel):
    model_config = ConfigDict(populate_by_name=True, use_enum_values=True)

    name: str = Field(min_length=1, max_length=120)
    item_ids: list[str] = Field(alias="itemIds", min_length=2, max_length=8)
    scene_tags: list[Occasion] = Field(
        default_factory=list, alias="sceneTags", max_length=7
    )
    source_type: OutfitSource = Field(default=OutfitSource.manual, alias="sourceType")
    source_id: str | None = Field(default=None, alias="sourceId", max_length=80)

    @field_validator("name", "source_id")
    @classmethod
    def strip_outfit_text(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("item_ids")
    @classmethod
    def unique_item_ids(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("itemIds 不能重复")
        return value


class SavedOutfitPatch(BaseModel):
    model_config = ConfigDict(populate_by_name=True, use_enum_values=True)

    name: str | None = Field(default=None, min_length=1, max_length=120)
    item_ids: list[str] | None = Field(
        default=None, alias="itemIds", min_length=2, max_length=8
    )
    scene_tags: list[Occasion] | None = Field(
        default=None, alias="sceneTags", max_length=7
    )

    @field_validator("name")
    @classmethod
    def strip_patch_name(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("item_ids")
    @classmethod
    def unique_patch_item_ids(cls, value):
        if value is not None and len(value) != len(set(value)):
            raise ValueError("itemIds 不能重复")
        return value


class NaturalSearchRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    query: str = Field(min_length=1, max_length=200)
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, alias="pageSize", ge=1, le=100)

    @field_validator("query")
    @classmethod
    def strip_query(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("query 不能为空")
        return value


class DictResponse(BaseModel):
    categories: list[str]
    seasons: list[str]
    styles: list[str]
    occasions: list[str]
    visibility: list[str]


def wardrobe_dict() -> dict:
    return {
        "categories": [entry.value for entry in Category],
        "seasons": [entry.value for entry in Season],
        "styles": [entry.value for entry in Style],
        "occasions": [entry.value for entry in Occasion],
        "visibility": [entry.value for entry in Visibility],
    }
