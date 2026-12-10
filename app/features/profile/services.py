from splent_framework.services.BaseService import BaseService

from app.features.dataset.repositories import DataSetRepository
from app.features.profile.repositories import UserProfileRepository


class UserProfileService(BaseService):
    #: Form fields that do not exist on the UserProfile model.
    NON_MODEL_FIELDS = ("submit", "csrf_token")

    def __init__(self):
        super().__init__(UserProfileRepository())
        self._datasets = DataSetRepository()

    def update_profile(self, user_profile_id, form):
        if form.validate():
            updates = {key: value for key, value in form.data.items() if key not in self.NON_MODEL_FIELDS}
            updated_instance = self.update(user_profile_id, **updates)
            return updated_instance, None

        return None, form.errors

    def summary_for_user(self, user_id: int, page: int, per_page: int = 5) -> dict:
        """Build the data needed by ``profile/summary.html`` for *user_id*."""
        pagination = self._datasets.paginate_for_user(user_id, page, per_page)
        return {
            "datasets": pagination.items,
            "pagination": pagination,
            "total_datasets": self._datasets.count_for_user(user_id),
        }


def build_session_view_items(sessions, current_session_token: str | None) -> list[dict]:
    items = []
    for session in sessions:
        is_current = bool(current_session_token and getattr(session, "session_token", None) == current_session_token)
        items.append(
            {
                "id": session.id,
                "device_info": session.device_info,
                "ip_address": session.ip_address,
                "created_at": session.created_at,
                "last_active_at": session.last_active_at,
                "is_current": is_current,
            }
        )
    return items


def get_owned_session(user_session_service, session_id: int, user_id: int):
    sessions = user_session_service.get_user_sessions(user_id)
    return next((s for s in sessions if s.id == session_id), None)
