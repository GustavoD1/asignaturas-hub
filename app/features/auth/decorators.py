from functools import wraps

from flask import abort
from flask_login import current_user, login_required


def role_required(*roles):
    """Allow only logged-in users whose role is one of ``roles``; anonymous users go to login."""

    def decorator(view_function):
        @wraps(view_function)
        @login_required
        def wrapper(*args, **kwargs):
            if not current_user.has_role(*roles):
                abort(403)
            return view_function(*args, **kwargs)

        return wrapper

    return decorator
