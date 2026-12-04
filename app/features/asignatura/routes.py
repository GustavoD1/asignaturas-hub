from flask import current_app, flash, redirect, render_template, url_for, abort, send_file, request, make_response
from flask_login import current_user, login_required

from app.features.asignatura import asignatura_bp
from app.features.asignatura.forms import AsignaturaForm
from app.features.asignatura.services import AsignaturaService
from app.features.dataset.services import DSDownloadRecordService

from uuid import uuid4



asignatura_service = AsignaturaService()


def render_upload_form(form, *, errores=()):
    return render_template(
        "asignatura/index.html",
        form=form,
        errores=errores,
    )


@asignatura_bp.route("/asignatura", methods=["GET"])
@login_required
def index():
    return render_upload_form(AsignaturaForm())


@asignatura_bp.route("/asignatura", methods=["POST"])
@login_required
def validate_upload():
    form = AsignaturaForm()
    if not form.validate_on_submit():
        return render_upload_form(form), 400

    archivos_validados, errores = asignatura_service.validate_upload(
        form.archivos.data
    )
    if errores:
        for error in errores:
            flash(error, "asignatura-upload-error")

        return redirect(url_for("asignatura.index"), code=303)

    try:
        dataset_id = asignatura_service.create_from_form(
            form=form,
            user_id=current_user.id,
            archivos_validados=archivos_validados,
        )
    except Exception:
        current_app.logger.exception("Could not save asignatura dataset")
        return render_upload_form(
            form,
            errores=[
                "No se pudo guardar el dataset. "
                "Vuelve a seleccionar los JSON e inténtalo de nuevo."
            ],
        ), 500

    flash(
        f"Dataset de asignaturas guardado (ID {dataset_id}).",
        "asignatura-upload-success",
    )
    return redirect(url_for("asignatura.index"), code=303)


@asignatura_bp.route("/asignatura/download/<int:dataset_id>", methods=["GET"])
@login_required
def download_dataset(dataset_id):
    dataset = asignatura_service.get_or_404(dataset_id)

    if dataset.user_id != current_user.id:
        abort(404)

    try:
        archive = asignatura_service.build_download_archive(dataset)
    except OSError:
        current_app.logger.exception(
            "Could not build archive for asignatura dataset %s", dataset_id
        )
        abort(500, description="No se pudo preparar la descarga del dataset.")

    existing_cookie = request.cookies.get("download_cookie")
    cookie = existing_cookie or str(uuid4())

    response = make_response(
        send_file(
            archive,
            mimetype="application/zip",
            as_attachment=True,
            download_name=f"asignaturas_{dataset_id}.zip",
        )
    )

    if not existing_cookie:
        response.set_cookie(
            "download_cookie",
            cookie,
            max_age=60 * 60 * 24 * 365 * 2,
        )

    DSDownloadRecordService().record_download(current_user, dataset_id, cookie)
    return response