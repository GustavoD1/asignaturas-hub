from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from splent_framework.utils.form_helpers import form_error, form_success

from app.features.auth.services import AuthenticationService, UserSessionService
from app.features.profile import profile_bp
from app.features.profile.forms import ChangePasswordForm, SessionActionForm, UserProfileForm
from app.features.profile.services import (
    UserProfileService,
    build_session_view_items,
    get_owned_session,
)

user_session_service = UserSessionService()
authentication_service = AuthenticationService()
user_profile_service = UserProfileService()


@profile_bp.route("/profile/edit", methods=["GET", "POST"])
@login_required
def edit_profile():
    profile = authentication_service.get_authenticated_user_profile()
    if not profile:
        return redirect(url_for("public.index"))

    # obj=profile prefills the form on GET; on POST it backfills any field
    # absent from the submitted data, so a partial edit keeps stored values.
    form = UserProfileForm(obj=profile)
    if request.method == "POST":
        result, errors = user_profile_service.update_profile(profile.id, form)
        if errors:
            return form_error("profile/edit.html", form, errors)
        return form_success("profile.edit_profile", "Profile updated successfully")

    return render_template("profile/edit.html", form=form)


@profile_bp.route("/profile/summary")
@login_required
def my_profile():
    page = request.args.get("page", 1, type=int)
    summary = user_profile_service.summary_for_user(current_user.id, page)
    return render_template(
        "profile/summary.html",
        user_profile=current_user.profile,
        user=current_user,
        **summary,
    )


@profile_bp.route("/profile/sessions", methods=["GET"])
@login_required
def list_sessions():
    sessions = user_session_service.get_user_sessions(current_user.id)
    current_token = getattr(current_user, "session_token", None)
    session_items = build_session_view_items(sessions, current_token)
    has_other_sessions = any(not item["is_current"] for item in session_items)
    form = SessionActionForm()

    return render_template(
        "profile/sessions.html",
        sessions=session_items,
        has_other_sessions=has_other_sessions,
        form=form,
    )


@profile_bp.route("/profile/sessions/<int:session_id>/revoke", methods=["POST"])
@login_required
def revoke_session(session_id: int):
    form = SessionActionForm()
    if not form.validate_on_submit():
        abort(400)

    target_session = get_owned_session(
        user_session_service=user_session_service,
        session_id=session_id,
        user_id=current_user.id,
    )
    if not target_session:
        abort(404)

    current_token = getattr(current_user, "session_token", None)
    if current_token and target_session.session_token == current_token:
        flash("You cannot close your current active session from here.", "warning")
        return redirect(url_for("profile.list_sessions"))

    revoked = user_session_service.revoke_session(
        session_id=session_id,
        user_id=current_user.id,
    )
    if not revoked:
        abort(404)

    flash("Session closed successfully.", "success")
    return redirect(url_for("profile.list_sessions"))


@profile_bp.route("/profile/sessions/revoke-others", methods=["POST"])
@login_required
def revoke_other_sessions():
    form = SessionActionForm()
    if not form.validate_on_submit():
        abort(400)

    current_token = getattr(current_user, "session_token", None)
    if not current_token:
        abort(400)

    revoked_count = user_session_service.revoke_other_sessions(
        user_id=current_user.id,
        current_session_token=current_token,
    )
    if revoked_count:
        flash(f"Closed {revoked_count} other active session(s).", "success")
    else:
        flash("No other active sessions to close.", "info")

    return redirect(url_for("profile.list_sessions"))


@profile_bp.route("/profile/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    form = ChangePasswordForm()

    if request.method == "POST":
        if not form.validate_on_submit():
            if form.csrf_token.errors:
                abort(400)
            return render_template("profile/change_password.html", form=form)

        success, error = user_profile_service.change_password(
            user=current_user._get_current_object(),
            current_password=form.current_password.data,
            new_password=form.new_password.data,
            user_session_service=user_session_service,
        )
        if not success:
            form.current_password.errors.append(error)
            flash(error, "danger")
            return render_template("profile/change_password.html", form=form)

        flash(
            "Password updated successfully. All other active sessions have been closed.",
            "success",
        )
        return redirect(url_for("profile.my_profile"))

    return render_template("profile/change_password.html", form=form)
