"""Roles: the ``role_required`` decorator, the admin users page and ``rosemary user:promote``."""

import uuid
from types import SimpleNamespace

import pytest
from flask_login import login_user
from werkzeug.exceptions import Forbidden

from app.features.auth.decorators import role_required
from app.features.auth.models import User
from app.features.auth.repositories import UserRepository
from app.features.auth.services import UserSessionService

pytestmark = pytest.mark.integration


@pytest.fixture
def make_user(test_app):
    def create(role="user"):
        with test_app.app_context():
            user = UserRepository().create(email=f"{role}-{uuid.uuid4().hex}@example.com", password="1234", role=role)
            # Trunk's user loader only accepts "<id>:<token>" for a tracked session.
            token = UserSessionService().create_session(user_id=user.id, user_agent="pytest", ip_address="127.0.0.1")
            return SimpleNamespace(id=user.id, email=user.email, login_id=f"{user.id}:{token.session_token}")

    return create


def role_of(test_app, user_id):
    with test_app.app_context():
        return User.query.get(user_id).role


@pytest.fixture
def client_as(test_client):
    def log_in(user):
        with test_client.session_transaction() as session:
            session["_user_id"] = user.login_id
            session["_fresh"] = True
        return test_client

    yield log_in
    with test_client.session_transaction() as session:
        session.clear()


def test_new_users_get_the_user_role(test_app):
    with test_app.app_context():
        assert UserRepository().create(email=f"{uuid.uuid4().hex}@example.com", password="1234").role == "user"


# --- decorator ---------------------------------------------------------------


@role_required("admin")
def admin_view():
    return "ok"


@role_required("admin", "curator")
def staff_view():
    return "ok"


@pytest.fixture
def call_as(test_app, make_user):
    def call(view, role):
        user_id = make_user(role).id if role else None
        with test_app.test_request_context("/"):
            if user_id:
                login_user(User.query.get(user_id))
            return view()

    return call


def test_decorator_sends_anonymous_visitors_to_login(call_as):
    response = call_as(admin_view, None)
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


@pytest.mark.parametrize("role", ["user", "curator"])
def test_decorator_forbids_roles_not_listed(call_as, role):
    with pytest.raises(Forbidden):
        call_as(admin_view, role)


def test_decorator_lets_the_listed_role_through(call_as):
    assert call_as(admin_view, "admin") == "ok"


@pytest.mark.parametrize(("role", "allowed"), [("admin", True), ("curator", True), ("user", False)])
def test_decorator_accepts_several_roles(call_as, role, allowed):
    if allowed:
        assert call_as(staff_view, role) == "ok"
    else:
        with pytest.raises(Forbidden):
            call_as(staff_view, role)


# --- admin page --------------------------------------------------------------


def test_admin_page_redirects_anonymous_visitors_to_login(test_client):
    response = test_client.get("/admin/users")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


@pytest.mark.parametrize("role", ["user", "curator"])
def test_admin_page_is_forbidden_to_non_admins(client_as, make_user, role):
    client = client_as(make_user(role))
    assert client.get("/admin/users").status_code == 403
    assert client.post(f"/admin/users/{make_user().id}/role", data={"role": "admin"}).status_code == 403


def test_admin_page_lists_users_with_their_roles(client_as, make_user):
    other = make_user("curator")
    response = client_as(make_user("admin")).get("/admin/users")

    assert response.status_code == 200
    assert other.email.encode() in response.data


def test_admin_can_change_a_users_role(test_app, client_as, make_user):
    target = make_user("user")
    response = client_as(make_user("admin")).post(f"/admin/users/{target.id}/role", data={"role": "curator"})

    assert response.status_code == 302
    assert role_of(test_app, target.id) == "curator"


def test_admin_cannot_set_an_unknown_role(test_app, client_as, make_user):
    target = make_user("user")
    response = client_as(make_user("admin")).post(f"/admin/users/{target.id}/role", data={"role": "superuser"})

    assert response.status_code == 400
    assert role_of(test_app, target.id) == "user"


def test_admin_cannot_demote_themselves(test_app, client_as, make_user):
    admin = make_user("admin")
    client_as(admin).post(f"/admin/users/{admin.id}/role", data={"role": "user"})

    assert role_of(test_app, admin.id) == "admin"


def test_changing_the_role_of_a_missing_user_is_404(client_as, make_user):
    assert client_as(make_user("admin")).post("/admin/users/999999/role", data={"role": "user"}).status_code == 404


# --- rosemary user:promote ---------------------------------------------------


def test_promote_command_makes_a_user_admin(test_app, make_user):
    from rosemary.commands.user_promote import user_promote

    target = make_user("user")
    result = test_app.test_cli_runner().invoke(user_promote, [target.email])

    assert result.exit_code == 0, result.output
    assert role_of(test_app, target.id) == "admin"


def test_promote_command_fails_for_an_unknown_email(test_app):
    from rosemary.commands.user_promote import user_promote

    result = test_app.test_cli_runner().invoke(user_promote, ["nobody@example.com"])
    assert result.exit_code != 0
    assert "No user with email" in result.output
