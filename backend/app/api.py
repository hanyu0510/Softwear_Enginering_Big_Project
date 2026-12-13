"""Single registration point for every business module router."""

from fastapi import APIRouter

from app.modules.admin.router import router as admin_router
from app.modules.community.router_fastapi import router as community_router
from app.modules.wardrobe.router import router as wardrobe_router
from app.modules.recommendation.router import router as recommendation_router
from app.modules.visualization.router import router as visualization_router


api_router = APIRouter(prefix="/api/v1")
community_router.routes[:] = [route for route in community_router.routes
    if not (route.path == "/users/{user_id}/follow")]
api_router.include_router(admin_router)
api_router.include_router(community_router)
api_router.include_router(wardrobe_router)
api_router.include_router(recommendation_router)
api_router.include_router(visualization_router)
