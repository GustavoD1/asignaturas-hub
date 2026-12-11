import os
from urllib.parse import urlsplit
from uuid import uuid4
from pathlib import Path
import shutil

import pytest
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait


from app import app, db
from app.features.auth.models import User
from app.features.dataset.models import DSDownloadRecord, DSMetaData, DSViewRecord, UVLDataset
from app.features.hubfile.models import HubfileDownloadRecord, HubfileViewRecord
from app.features.dataset.storage import dataset_upload_dir
from app.features.explore.search_index import create_search_client
from app.features.explore.search_sync import DATASET_INDEX, commit_dataset_change
from tests.selenium_support import close_driver, get_host_for_selenium_testing, initialize_driver

pytestmark = pytest.mark.e2e

UPLOAD_DATASET = """
const [title, done] = arguments;

(async () => {
    const file = new FormData();
    const filename = `${title.replaceAll(" ", "-")}.uvl`;
    file.set("file", new File(["features\\n\\tRoot\\n"], filename, {type: "text/plain"}));

    const upload = await fetch("/dataset/file/upload", {method: "POST", body: file});
    const uploaded = await upload.json();
    if (!upload.ok) {
        return {step: "file upload", status: upload.status, body: uploaded};
    }

    const form = new FormData();
    form.set("csrf_token", document.querySelector("#csrf_token").value);
    form.set("title", title);
    form.set("desc", "Tokenless Fakenodo end-to-end test");
    form.set("publication_type", "none");
    form.set("feature_models-0-uvl_filename", uploaded.filename);
    form.set("feature_models-0-title", "Test feature model");
    form.set("feature_models-0-desc", "Feature model for the Fakenodo end-to-end test");
    form.set("feature_models-0-publication_type", "none");

    const publication = await fetch("/dataset/upload", {method: "POST", body: form});
    return {step: "publication", status: publication.status, body: await publication.json()};
})().then(done).catch(error => done({error: String(error)}));
"""

FOLLOW_RECORD_LINK = """
const [url, done] = arguments;

fetch(url)
    .then(async response => {
        if (!response.ok) {
            return {status: response.status, url: response.url};
        }
        return {status: response.status, body: await response.json()};
    })
    .then(done)
    .catch(error => done({error: String(error)}));
"""


@pytest.fixture
def fakenodo_dataset_title():
    api_url = urlsplit(os.getenv("ZENODO_API_URL", ""))
    if api_url.hostname != "fakenodo" or os.getenv("ZENODO_ACCESS_TOKEN"):
        pytest.skip("Run with ZENODO_API_URL pointing to fakenodo and no Zenodo access token.")

    title = f"Fakenodo e2e {uuid4().hex}"
    yield title

    with app.app_context():
        user = db.session.execute(
            db.select(User).where(User.email == "user1@example.com")
        ).scalar_one()
        filename = f"{title.replace(' ', '-')}.uvl"
        (Path(user.temp_folder()) / filename).unlink(missing_ok=True)

        statement = (
            db.select(UVLDataset)
            .join(UVLDataset.ds_meta_data)
            .where(DSMetaData.title == title, UVLDataset.user_id == user.id)
        )
        dataset = db.session.execute(statement).scalar_one_or_none()
        if dataset is None:
            return

        dataset_id = dataset.id
        upload_dir = dataset_upload_dir(user.id, dataset_id)
        metadata = dataset.ds_meta_data
        file_ids = [file.id for file in dataset.files()]

        if file_ids:
            db.session.execute(db.delete(HubfileViewRecord).where(HubfileViewRecord.file_id.in_(file_ids)))
            db.session.execute(db.delete(HubfileDownloadRecord).where(HubfileDownloadRecord.file_id.in_(file_ids)))

        db.session.execute(db.delete(DSViewRecord).where(DSViewRecord.dataset_id == dataset_id))
        db.session.execute(db.delete(DSDownloadRecord).where(DSDownloadRecord.dataset_id == dataset_id))

        db.session.delete(dataset)
        db.session.flush()
        db.session.delete(metadata)
        commit_dataset_change(dataset_id)

        if upload_dir.exists():
            shutil.rmtree(upload_dir)

        client = create_search_client()
        if client is not None:
            with client:
                assert not client.exists(index=DATASET_INDEX, id=str(dataset_id)), (
                    f"Dataset {dataset_id} is still present in Elasticsearch after teardown."
                )


def test_tokenless_upload_opens_the_published_fakenodo_record(fakenodo_dataset_title):
    title = fakenodo_dataset_title
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        wait = WebDriverWait(driver, 15)
        driver.set_script_timeout(60)

        driver.get(f"{host}/login")
        driver.find_element(By.NAME, "email").send_keys("user1@example.com")
        driver.find_element(By.NAME, "password").send_keys("1234")
        driver.find_element(By.ID, "submit").click()
        wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, 'a[href="/logout"]')))

        driver.get(f"{host}/dataset/upload")
        wait.until(EC.presence_of_element_located((By.ID, "csrf_token")))
        result = driver.execute_async_script(UPLOAD_DATASET, title)
        assert result.get("status") == 200, result

        driver.get(f"{host}/dataset/list")
        dataset_link = wait.until(EC.presence_of_element_located((By.LINK_TEXT, title)))
        dataset_path = urlsplit(dataset_link.get_attribute("href")).path
        assert dataset_path.startswith("/doi/"), dataset_path
        expected_doi = dataset_path.removeprefix("/doi/").rstrip("/")

        # Open the canonical URL on the origin that already served My datasets.
        current_url = urlsplit(driver.current_url)
        browser_origin = f"{current_url.scheme}://{current_url.netloc}"
        driver.get(f"{browser_origin}{dataset_path.rstrip('/')}/")
        heading = wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, "h1")))
        assert heading.text.strip() == title

        record_link = wait.until(
            EC.presence_of_element_located(
                (By.XPATH, "//div[span[normalize-space()='Zenodo record']]/following-sibling::div/a")
            )
        )
        record_url = record_link.get_attribute("href")
        assert urlsplit(record_url).path.startswith("/fakenodo/records/"), record_url

        record = driver.execute_async_script(FOLLOW_RECORD_LINK, record_url)
        assert record.get("status") == 200, record
        assert record["body"]["metadata"]["title"] == title
        assert record["body"]["doi"] == expected_doi
        assert record["body"]["submitted"] is True
    finally:
        close_driver(driver)
