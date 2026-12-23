"""Bridge the existing recommendation engine to the team's live data."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.modules.account.service import read_preferences
from app.modules.wardrobe.service import list_recommendation_candidates
from recommendation.repositories import WardrobePort

from . import pixel


class TeamWardrobe(WardrobePort):
    def __init__(self, session: Session, database):
        self.session = session
        self.database = database

    def items(self, user_id: str, include_wish: bool) -> list[dict]:
        scope = "owned_and_wish" if include_wish else "owned"
        return [
            {
                **item,
                "user_id": user_id,
                "image_url": item["imageUrl"],
                "verify_status": "confirmed",
                "source_visibility": "public" if item["source"] == "wish" else "private",
                "deleted": False,
            }
            for item in list_recommendation_candidates(self.session, user_id, scope)
        ]

    def recommendation_items(self, user_id: str, request: dict) -> list[dict]:
        items = super().recommendation_items(user_id, request)
        return pixel.selection(items, pixel.matches(self.session, user_id), request)

    def preferences(self, user_id: str) -> dict:
        with self.database.connection() as conn:
            return read_preferences(conn, user_id)

    def current_city_id(self, user_id: str) -> str | None:
        # Account profile has no verified city field yet. The test UI asks for a city.
        return None

    def still_available(self, user_id: str, source: str, item_id: str) -> bool:
        return any(
            item["source"] == source and item["id"] == item_id
            for item in list_recommendation_candidates(
                self.session, user_id, "owned_and_wish" if source == "wish" else "owned"
            )
        )
