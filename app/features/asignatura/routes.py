from uuid import uuid4

from flask import abort, current_app, flash, make_response, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from flask_wtf import FlaskForm

from app import db
from app.features.asignatura import asignatura_bp
from app.features.asignatura.forms import AsignaturaEditForm, AsignaturaForm
from app.features.asignatura.services import AsignaturaService
from app.features.asignatura.validators import AsignaturaValidationError
from app.features.dataset.services import DSDownloadRecordService

asignatura_service = AsignaturaService()


def render_upload_form(form, *, errores=()):
    return render_template(
        "asignatura/index.html",
        form=form,
        errores=errores,
    )


def _publish_saved_dataset(dataset):
    """Publica un dataset local desde la subida o la pantalla de edición."""
    dataset_id = dataset.id

    try:
        doi = asignatura_service.publish_to_zenodo(dataset)
    except AsignaturaValidationError as error:
        flash(str(error), "asignatura-upload-error")
    except Exception:
        current_app.logger.exception("Could not publish asignatura dataset %s", dataset_id)
        flash(
            "El dataset sigue guardado. La publicación está pendiente; " "puedes reintentarla.",
            "asignatura-upload-error",
        )
    else:
        flash(f"Dataset publicado. DOI: {doi}", "asignatura-upload-success")
        return redirect(url_for("asignatura.index"), code=303)

    return redirect(
        url_for("asignatura.edit_dataset", dataset_id=dataset_id),
        code=303,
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

    archivos_validados, errores = asignatura_service.validate_upload(form.archivos.data)
    if errores:
        for error in errores:
            flash(error, "asignatura-upload-error")

        return redirect(url_for("asignatura.index"), code=303)

    try:
        dataset_id = asignatura_service.create_from_form(
            form=form,
            current_user=current_user,
            archivos_validados=archivos_validados,
        )
    except Exception:
        current_app.logger.exception("Could not save asignatura dataset")
        return (
            render_upload_form(
                form,
                errores=["No se pudo guardar el dataset. " "Vuelve a seleccionar los JSON e inténtalo de nuevo."],
            ),
            500,
        )

    # El dataset ya está guardado cuando empieza la publicación externa.
    if form.publish.data:
        dataset = asignatura_service.get_or_404(dataset_id)
        return _publish_saved_dataset(dataset)

    flash(
        f"Dataset de asignaturas guardado (ID {dataset_id}).",
        "asignatura-upload-success",
    )
    return redirect(
        url_for("asignatura.edit_dataset", dataset_id=dataset_id),
        code=303,
    )


@asignatura_bp.route("/asignatura/download/<int:dataset_id>", methods=["GET"])
def download_dataset(dataset_id):
    dataset = asignatura_service.get_or_404(dataset_id)

    is_owner = current_user.is_authenticated and dataset.user_id == current_user.id
    if not dataset.ds_meta_data.dataset_doi and not is_owner:
        abort(404)

    try:
        archive = asignatura_service.build_download_archive(dataset)
    except OSError:
        current_app.logger.exception("Could not build archive for asignatura dataset %s", dataset_id)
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


@asignatura_bp.route("/asignatura/edit/<int:dataset_id>", methods=["GET", "POST"])
@login_required
def edit_dataset(dataset_id):
    dataset = asignatura_service.get_or_404(dataset_id)

    if dataset.user_id != current_user.id:
        abort(404)

    metadata = dataset.ds_meta_data
    if metadata.dataset_doi:
        abort(409, description="Este dataset ya está publicado.")

    form = AsignaturaEditForm(
        data={
            "title": metadata.title,
            "desc": metadata.description,
            "publication_type": metadata.publication_type.value,
            "publication_doi": metadata.publication_doi,
            "tags": metadata.tags,
        }
    )
    archivos_actuales = asignatura_service.list_download_files(dataset)
    marked_ids = set()

    def render_edit(status=200, *, errores=()):
        return (
            render_template(
                "asignatura/index.html",
                form=form,
                dataset=dataset,
                archivos_actuales=archivos_actuales,
                marked_ids=marked_ids,
                publish_form=FlaskForm(),
                errores=errores,
            ),
            status,
        )

    if request.method == "GET":
        return render_edit()

    # El borrador remoto debe seguir correspondiendo al dataset local.
    if metadata.deposition_id is not None:
        return render_edit(
            409,
            errores=["La publicación ya se ha iniciado. " "Reinténtala antes de cambiar el dataset."],
        )

    try:
        marked_ids = {int(value) for value in request.form.getlist("remove_file_ids")}
    except ValueError:
        return render_edit(400, errores=["La selección de archivos no es válida."])

    if not form.validate_on_submit():
        return render_edit(400)

    archivos_validados, errores = asignatura_service.validate_upload(form.archivos.data or [])
    if errores:
        return render_edit(400, errores=errores)

    try:
        asignatura_service.update_from_form(dataset, form, archivos_validados, marked_ids)
    except AsignaturaValidationError as error:
        return render_edit(400, errores=[str(error)])
    except Exception:
        current_app.logger.exception("Could not update asignatura dataset %s", dataset_id)
        return render_edit(500, errores=["No se pudieron guardar los cambios."])

    flash("Cambios guardados.", "asignatura-upload-success")
    return redirect(
        url_for("asignatura.edit_dataset", dataset_id=dataset_id),
        code=303,
    )


@asignatura_bp.route("/asignatura/publish/<int:dataset_id>", methods=["POST"])
@login_required
def publish_dataset(dataset_id):
    dataset = asignatura_service.get_or_404(dataset_id)

    if dataset.user_id != current_user.id:
        abort(404)

    if not FlaskForm().validate_on_submit():
        abort(400)

    return _publish_saved_dataset(dataset)


@asignatura_bp.route("/asignatura/recover/<int:dataset_id>", methods=["POST"])
@login_required
def recover_legacy_draft(dataset_id):
    dataset = asignatura_service.get_or_404(dataset_id)
    if dataset.user_id != current_user.id:
        abort(404)

    if not FlaskForm().validate_on_submit():
        abort(400)

    metadata = dataset.ds_meta_data
    if metadata.dataset_doi or metadata.deposition_id is None or metadata.zenodo_api_url:
        abort(409, description="Solo se pueden recuperar borradores con un depósito de origen desconocido.")

    metadata.deposition_id = None
    db.session.commit()

    flash(
        "Se ha desvinculado el depósito anterior. Puedes editar el borrador o iniciar una publicación nueva.",
        "asignatura-upload-success",
    )
    return redirect(url_for("asignatura.edit_dataset", dataset_id=dataset_id), code=303)
