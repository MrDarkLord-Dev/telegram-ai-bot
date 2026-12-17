from aiogram import Router

from .common import general_router, router as common_router
from .images import router as images_router
from .media import router as media_router
from .talk import router as talk_router
from .tasks import router as tasks_router


def get_main_router() -> Router:
    main_router = Router()
    main_router.include_routers(
        common_router,
        tasks_router,
        talk_router,
        images_router,
        media_router,
        general_router,
    )
    return main_router
