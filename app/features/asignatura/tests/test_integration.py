"""HTTP integration tests for the asignatura feature.

Drive the application through the Flask test client. The ``test_client``
fixture from splent_framework rebuilds a clean DB per test for full isolation.
"""

import io
import json
from zipfile import ZipFile

import pytest

from app import db
from app.features.asignatura.models import AsignaturaDataset
from app.features.dataset.models import DSDownloadRecord, DSMetaData
from app.features.zenodo.services import ZenodoService

pytestmark = pytest.mark.integration


def test_asignatura_index_redirects_anonymous_users_to_login(test_client):
    response = test_client.get("/asignatura", follow_redirects=False)

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_asignatura_index_responds_for_authenticated_users(test_client):
    signup_response = test_client.post(
        "/signup/",
        data={
            "email": "asignatura-owner@example.com",
            "password": "ownerpass",
            "name": "Laura",
            "surname": "Test",
        },
        follow_redirects=False,
    )
    assert signup_response.status_code in (302, 303)

    response = test_client.get("/asignatura", follow_redirects=False)

    assert response.status_code == 200


def _json_file(codigo, filename):
    content = json.dumps(
        {
            "codigo": codigo,
            "nombre": "Fundamentos de Programación",
            "curso": 1,
            "duracion": "A",
            "creditos": 12.0,
            "tipo_formacion": "FB",
            "departamento": "Lenguajes y Sistemas Informáticos",
            "profesores": ["Nombre Apellido"],
            "url_ficha": "https://www.us.es/2050006",
        }
    ).encode("utf-8")
    return io.BytesIO(content), filename


def _dataset_form(title):
    return {"title": title, "desc": "Descripción del dataset", "publication_type": "none"}


@pytest.fixture
def editable_dataset(test_client, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    response = test_client.post(
        "/signup/",
        data={
            "email": "edit-owner@example.com",
            "password": "ownerpass",
            "name": "Laura",
            "surname": "Test",
        },
    )
    assert response.status_code in (302, 303)

    data = _dataset_form("Plan original")
    data["authors-0-name"] = "Autora original"
    data["archivos"] = [
        _json_file("2050006", "primera.json"),
        _json_file("2050007", "segunda.json"),
    ]
    response = test_client.post("/asignatura", data=data)
    assert response.status_code == 303

    with test_client.application.app_context():
        dataset = db.session.execute(
            db.select(AsignaturaDataset).join(AsignaturaDataset.ds_meta_data).where(DSMetaData.title == "Plan original")
        ).scalar_one()
        return dataset.id


def _downloaded_subjects(client, dataset_id):
    response = client.get(f"/asignatura/download/{dataset_id}")
    try:
        assert response.status_code == 200
        with ZipFile(io.BytesIO(response.data)) as archive:
            return {name: json.loads(archive.read(name))["codigo"] for name in archive.namelist()}
    finally:
        response.close()


def test_edit_metadata_keeps_existing_files(test_client, editable_dataset):
    url = f"/asignatura/edit/{editable_dataset}"
    page = test_client.get(url)
    assert page.status_code == 200
    assert "Plan original" in page.get_data(as_text=True)
    assert "Autora original" in page.get_data(as_text=True)

    data = _dataset_form("Plan actualizado")
    data["authors-0-name"] = "Autora nueva"
    response = test_client.post(url, data=data)
    assert response.status_code == 303

    page = test_client.get(url).get_data(as_text=True)
    assert "Plan actualizado" in page
    assert "Autora original" in page
    assert "Autora nueva" not in page
    assert _downloaded_subjects(test_client, editable_dataset) == {
        "primera.json": "2050006",
        "segunda.json": "2050007",
    }


def _stored_file_id(client, dataset_id, codigo):
    with client.application.app_context():
        dataset = db.session.get(AsignaturaDataset, dataset_id)
        return next(subject.asignatura_file_id for subject in dataset.asignaturas if subject.codigo == codigo)


def test_edit_adds_json_without_removing_existing_files(test_client, editable_dataset):
    data = _dataset_form("Plan actualizado")
    data["archivos"] = _json_file("2050008", "nueva.json")

    response = test_client.post(f"/asignatura/edit/{editable_dataset}", data=data)

    assert response.status_code == 303
    assert _downloaded_subjects(test_client, editable_dataset) == {
        "primera.json": "2050006",
        "segunda.json": "2050007",
        "nueva.json": "2050008",
    }


@pytest.mark.parametrize("add_replacement", [False, True])
def test_edit_removes_only_selected_file(test_client, editable_dataset, add_replacement):
    remove_id = _stored_file_id(test_client, editable_dataset, "2050006")
    data = _dataset_form("Plan actualizado")
    data["remove_file_ids"] = str(remove_id)
    expected = {"segunda.json": "2050007"}

    if add_replacement:
        data["archivos"] = _json_file("2050008", "nueva.json")
        expected["nueva.json"] = "2050008"

    response = test_client.post(f"/asignatura/edit/{editable_dataset}", data=data)

    assert response.status_code == 303
    assert _downloaded_subjects(test_client, editable_dataset) == expected
    with test_client.application.app_context():
        dataset = db.session.get(AsignaturaDataset, editable_dataset)
        assert {subject.codigo for subject in dataset.asignaturas} == set(expected.values())


def test_edit_rejects_file_id_from_another_dataset(test_client, editable_dataset):
    data = _dataset_form("Otro plan")
    data["archivos"] = _json_file("2050009", "otro.json")
    assert test_client.post("/asignatura", data=data).status_code == 303

    with test_client.application.app_context():
        other_dataset = db.session.execute(
            db.select(AsignaturaDataset).join(AsignaturaDataset.ds_meta_data).where(DSMetaData.title == "Otro plan")
        ).scalar_one()
        other_dataset_id = other_dataset.id

    foreign_id = _stored_file_id(test_client, other_dataset_id, "2050009")
    data = _dataset_form("Cambio rechazado")
    data["remove_file_ids"] = str(foreign_id)

    response = test_client.post(f"/asignatura/edit/{editable_dataset}", data=data)

    assert response.status_code == 400
    assert _downloaded_subjects(test_client, other_dataset_id) == {
        "otro.json": "2050009",
    }
    assert _downloaded_subjects(test_client, editable_dataset) == {
        "primera.json": "2050006",
        "segunda.json": "2050007",
    }


def test_invalid_replacement_keeps_metadata_and_files(test_client, editable_dataset):
    data = _dataset_form("Título que no debe guardarse")
    data["archivos"] = [
        _json_file("2050008", "valida.json"),
        _json_file("123456", "invalida.json"),
    ]
    data["remove_file_ids"] = str(_stored_file_id(test_client, editable_dataset, "2050006"))
    url = f"/asignatura/edit/{editable_dataset}"

    response = test_client.post(url, data=data)
    assert response.status_code == 400
    assert "invalida.json" in response.get_data(as_text=True)

    assert "Plan original" in test_client.get(url).get_data(as_text=True)
    assert _downloaded_subjects(test_client, editable_dataset) == {
        "primera.json": "2050006",
        "segunda.json": "2050007",
    }


def test_other_user_cannot_edit_dataset(test_client, editable_dataset):
    app = test_client.application
    other_client = app.test_client()
    url = f"/asignatura/edit/{editable_dataset}"

    with app.app_context():
        signup = other_client.post(
            "/signup/",
            data={
                "email": "edit-other@example.com",
                "password": "otherpass",
                "name": "Otra",
                "surname": "Persona",
            },
            follow_redirects=False,
        )
        assert signup.status_code in (302, 303)

    with app.app_context():
        response = other_client.get(url, follow_redirects=False)
        assert response.status_code == 404

    with app.app_context():
        response = other_client.post(
            url,
            data=_dataset_form("Cambio ajeno"),
            follow_redirects=False,
        )
        assert response.status_code == 404


def test_publish_resumes_existing_deposition(test_client, editable_dataset, monkeypatch):
    api_url = "http://fakenodo:5000/api/deposit/depositions"
    monkeypatch.setenv("ZENODO_API_URL", api_url)

    created = []
    uploaded = []
    published = []
    lookups = []
    doi = "10.0000/asignaturas.42"

    def create_deposition(self, dataset, *, source_keyword):
        assert source_keyword == "asignaturas"
        assert dataset.ds_meta_data.title == "Plan original"
        assert [author.name for author in dataset.ds_meta_data.authors] == [
            "Test, Laura",
            "Autora original",
        ]
        created.append(dataset.id)
        return {"id": 42}

    def upload_file(self, deposition_id, file_path, filename):
        assert deposition_id == 42
        assert file_path.is_file()
        uploaded.append(filename)

    def publish(self, deposition_id):
        published.append(deposition_id)
        if len(published) == 1:
            raise RuntimeError("Temporary publication failure")
        return {"doi": doi}

    def get_deposition(self, deposition_id):
        lookups.append((self.ZENODO_API_URL, deposition_id))
        return {"files": [{"filename": name} for name in uploaded]}

    monkeypatch.setattr(ZenodoService, "create_new_deposition", create_deposition)
    monkeypatch.setattr(ZenodoService, "upload_local_file", upload_file)
    monkeypatch.setattr(ZenodoService, "publish_deposition", publish)
    monkeypatch.setattr(ZenodoService, "get_deposition", get_deposition)

    url = f"/asignatura/publish/{editable_dataset}"

    # El primer intento crea el depósito, pero falla al publicarlo.
    assert test_client.post(url).status_code == 303

    with test_client.application.app_context():
        dataset = db.session.get(AsignaturaDataset, editable_dataset)
        assert dataset.ds_meta_data.deposition_id == 42
        assert dataset.ds_meta_data.zenodo_api_url == api_url
        assert dataset.ds_meta_data.dataset_doi is None

    # Con el sandbox activo, se bloquea el reintento antes de consultar el ID.
    monkeypatch.setenv("ZENODO_API_URL", "https://sandbox.zenodo.org/api/deposit/depositions")
    assert test_client.post(url).status_code == 303
    assert lookups == []
    assert published == [42]

    with test_client.application.app_context():
        dataset = db.session.get(AsignaturaDataset, editable_dataset)
        assert dataset.ds_meta_data.dataset_doi is None
        assert dataset.ds_meta_data.zenodo_api_url == api_url

    # Al volver a Fakenodo, se retoma el depósito original y se publica.
    monkeypatch.setenv("ZENODO_API_URL", api_url)
    assert test_client.post(url).status_code == 303

    with test_client.application.app_context():
        dataset = db.session.get(AsignaturaDataset, editable_dataset)
        assert dataset.ds_meta_data.dataset_doi == doi

    assert created == [editable_dataset]
    assert lookups == [(api_url, 42)]
    assert sorted(uploaded) == ["primera.json", "segunda.json"]
    assert published == [42, 42]


@pytest.mark.parametrize("doi", [None, "", "10.1234/public-download"])
def test_other_user_download_requires_publication(test_client, editable_dataset, doi):
    app = test_client.application
    other_client = app.test_client()

    # Create and authenticate a different user.
    with app.app_context():
        signup = other_client.post(
            "/signup/",
            data={
                "email": "download-other@example.com",
                "password": "otherpass",
                "name": "Otro",
                "surname": "Usuario",
            },
            follow_redirects=False,
        )

        assert signup.status_code in (302, 303)

    with app.app_context():
        dataset = db.session.get(AsignaturaDataset, editable_dataset)
        dataset.ds_meta_data.dataset_doi = doi
        db.session.commit()

    with app.app_context():
        if doi:
            assert _downloaded_subjects(other_client, editable_dataset) == {
                "primera.json": "2050006",
                "segunda.json": "2050007",
            }
        else:
            response = other_client.get(f"/asignatura/download/{editable_dataset}")
            assert response.status_code == 404

    with app.app_context():
        records = DSDownloadRecord.query.filter_by(dataset_id=editable_dataset).all()
        if doi:
            owner_id = db.session.get(AsignaturaDataset, editable_dataset).user_id
            assert len(records) == 1
            assert records[0].user_id is not None
            assert records[0].user_id != owner_id
        else:
            assert not records


@pytest.mark.parametrize("doi", [None, "", "10.1234/public-download"])
def test_anonymous_download_requires_publication(test_client, editable_dataset, doi):
    app = test_client.application
    with app.app_context():
        dataset = db.session.get(AsignaturaDataset, editable_dataset)
        dataset.ds_meta_data.dataset_doi = doi
        db.session.commit()

    anonymous = app.test_client()
    with app.app_context():
        if doi:
            assert _downloaded_subjects(anonymous, editable_dataset) == {
                "primera.json": "2050006",
                "segunda.json": "2050007",
            }
        else:
            response = anonymous.get(f"/asignatura/download/{editable_dataset}")
            assert response.status_code == 404

    with app.app_context():
        records = DSDownloadRecord.query.filter_by(dataset_id=editable_dataset).all()
        if doi:
            assert len(records) == 1
            assert records[0].user_id is None
        else:
            assert not records


def test_owner_can_download_published_dataset(test_client, editable_dataset):
    with test_client.application.app_context():
        dataset = db.session.get(AsignaturaDataset, editable_dataset)
        dataset.ds_meta_data.dataset_doi = "10.1234/public-download"
        db.session.commit()

    assert _downloaded_subjects(test_client, editable_dataset) == {
        "primera.json": "2050006",
        "segunda.json": "2050007",
    }


def test_owner_can_unlink_a_legacy_draft_and_edit_it_again(test_client, editable_dataset):
    with test_client.application.app_context():
        dataset = db.session.get(AsignaturaDataset, editable_dataset)
        dataset.ds_meta_data.deposition_id = 42
        db.session.commit()

    edit_url = f"/asignatura/edit/{editable_dataset}"
    recover_url = f"/asignatura/recover/{editable_dataset}"

    page = test_client.get(edit_url)
    assert recover_url in page.get_data(as_text=True)
    assert test_client.post(recover_url).status_code == 303
    assert test_client.post(edit_url, data=_dataset_form("Plan recuperado")).status_code == 303

    with test_client.application.app_context():
        dataset = db.session.get(AsignaturaDataset, editable_dataset)
        assert dataset.ds_meta_data.deposition_id is None
        assert dataset.ds_meta_data.dataset_doi is None
        assert dataset.ds_meta_data.title == "Plan recuperado"


@pytest.mark.parametrize(
    "doi, api_url",
    [
        ("10.1234/legacy-record", None),
        (None, "https://sandbox.zenodo.org/api/deposit/depositions"),
    ],
)
def test_recovery_rejects_published_or_known_origin_datasets(test_client, editable_dataset, doi, api_url):
    with test_client.application.app_context():
        dataset = db.session.get(AsignaturaDataset, editable_dataset)
        dataset.ds_meta_data.deposition_id = 42
        dataset.ds_meta_data.dataset_doi = doi
        dataset.ds_meta_data.zenodo_api_url = api_url
        db.session.commit()

    response = test_client.post(f"/asignatura/recover/{editable_dataset}")

    assert response.status_code == 409
    with test_client.application.app_context():
        dataset = db.session.get(AsignaturaDataset, editable_dataset)
        assert dataset.ds_meta_data.deposition_id == 42


def test_other_user_cannot_recover_a_legacy_draft(test_client, editable_dataset):
    app = test_client.application

    with app.app_context():
        dataset = db.session.get(AsignaturaDataset, editable_dataset)
        dataset.ds_meta_data.deposition_id = 42
        db.session.commit()

    other_client = app.test_client()
    with app.app_context():
        signup = other_client.post(
            "/signup/",
            data={
                "email": "recovery-other@example.com",
                "password": "otherpass",
                "name": "Otra",
                "surname": "Persona",
            },
            follow_redirects=False,
        )
        assert signup.status_code in (302, 303)

    with app.app_context():
        response = other_client.post(
            f"/asignatura/recover/{editable_dataset}",
            follow_redirects=False,
        )
        assert response.status_code == 404

    with app.app_context():
        dataset = db.session.get(AsignaturaDataset, editable_dataset)
        assert dataset.ds_meta_data.deposition_id == 42


@pytest.mark.parametrize("doi", [None, "10.5281/zenodo.42"])
def test_restore_origin_updates_a_verified_legacy_dataset(test_client, editable_dataset, monkeypatch, doi):
    from rosemary.commands.zenodo_restore_origin import zenodo_restore_origin

    app = test_client.application
    with app.app_context():
        dataset = db.session.get(AsignaturaDataset, editable_dataset)
        dataset.ds_meta_data.deposition_id = 42
        dataset.ds_meta_data.dataset_doi = doi
        db.session.commit()

    result = app.test_cli_runner().invoke(
        zenodo_restore_origin,
        [str(editable_dataset), "42", "sandbox", "--verified"],
    )
    assert result.exit_code == 0, result.output

    monkeypatch.setenv("ZENODO_API_URL", "http://fakenodo:5000/api/deposit/depositions")
    with app.app_context():
        dataset = db.session.get(AsignaturaDataset, editable_dataset)
        assert dataset.ds_meta_data.zenodo_api_url == "https://sandbox.zenodo.org/api/deposit/depositions"
        expected_link = "https://sandbox.zenodo.org/records/42" if doi else None
        assert dataset.get_zenodo_url() == expected_link

    if doi is None:
        page = test_client.get(f"/asignatura/edit/{editable_dataset}").get_data(as_text=True)
        assert "Reintentar publicación" in page
        assert f"/asignatura/recover/{editable_dataset}" not in page


@pytest.mark.parametrize(
    "arguments",
    [
        ["42", "sandbox"],
        ["99", "sandbox", "--verified"],
    ],
)
def test_restore_origin_requires_verification_and_matching_deposition_id(test_client, editable_dataset, arguments):
    from rosemary.commands.zenodo_restore_origin import zenodo_restore_origin

    app = test_client.application
    with app.app_context():
        dataset = db.session.get(AsignaturaDataset, editable_dataset)
        dataset.ds_meta_data.deposition_id = 42
        db.session.commit()

    result = app.test_cli_runner().invoke(
        zenodo_restore_origin,
        [str(editable_dataset), *arguments],
    )
    assert result.exit_code != 0

    with app.app_context():
        dataset = db.session.get(AsignaturaDataset, editable_dataset)
        assert dataset.ds_meta_data.zenodo_api_url is None


def test_restore_origins_imports_an_atomic_batch(test_client, editable_dataset, tmp_path, monkeypatch):
    from rosemary.commands.zenodo_restore_origin import zenodo_restore_origins

    app = test_client.application
    with app.app_context():
        dataset = db.session.get(AsignaturaDataset, editable_dataset)
        dataset.ds_meta_data.deposition_id = 42
        dataset.ds_meta_data.dataset_doi = "10.5281/zenodo.42"
        db.session.commit()

    manifest = tmp_path / "verified-origins.csv"
    header = "dataset_id,deposition_id,backend\n"
    valid_row = f"{editable_dataset},42,production\n"
    manifest.write_text(header + valid_row + f"{editable_dataset},99,sandbox\n", encoding="utf-8")

    runner = app.test_cli_runner()
    result = runner.invoke(zenodo_restore_origins, [str(manifest), "--verified"])
    assert result.exit_code != 0
    assert "CSV line 3" in result.output

    with app.app_context():
        dataset = db.session.get(AsignaturaDataset, editable_dataset)
        assert dataset.ds_meta_data.zenodo_api_url is None

    manifest.write_text(header + valid_row, encoding="utf-8")
    result = runner.invoke(zenodo_restore_origins, [str(manifest), "--verified"])
    assert result.exit_code == 0, result.output

    monkeypatch.setenv("ZENODO_API_URL", "http://fakenodo:5000/api/deposit/depositions")
    with app.app_context():
        dataset = db.session.get(AsignaturaDataset, editable_dataset)
        assert dataset.get_zenodo_url() == "https://zenodo.org/records/42"
