"""Browser tests for API key management in the user profile."""

import uuid

import pytest
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from app import app, db
from app.features.api_keys.models import ApiKey
from app.features.auth.models import User
from tests.selenium_support import (
    close_driver,
    get_host_for_selenium_testing,
    initialize_driver,
)

from selenium.webdriver.common.keys import Keys
from selenium.common.exceptions import StaleElementReferenceException
from selenium.common.exceptions import TimeoutException


pytestmark = pytest.mark.e2e

USER_EMAIL = "user1@example.com"
USER_PASSWORD = "1234"


@pytest.fixture
def test_key_name():
    """Generate a unique name and clean up only the key created by this test."""
    name = f"selenium-{uuid.uuid4().hex[:12]}"

    with app.app_context():
        assert db.engine.url.database == "uvlhubdb"

    yield name

    with app.app_context():
        user = User.query.filter_by(email=USER_EMAIL).first()

        if user is not None:
            keys = ApiKey.query.filter_by(
                user_id=user.id,
                name=name,
            ).all()

            for key in keys:
                db.session.delete(key)

            db.session.commit()


def open_profile(driver):
    """Log in with the seeded user and open the profile page."""
    host = get_host_for_selenium_testing()

    driver.get(f"{host}/login")
    driver.find_element(By.NAME, "email").send_keys(USER_EMAIL)
    driver.find_element(By.NAME, "password").send_keys(USER_PASSWORD)
    driver.find_element(By.ID, "submit").click()

    WebDriverWait(driver, 15).until(
        EC.presence_of_element_located(
            (By.CSS_SELECTOR, 'a[href="/logout"]')
        )
    )

    driver.get(f"{host}/profile/summary")

    WebDriverWait(driver, 15).until(
        EC.element_to_be_clickable((By.ID, "api-key-create"))
    )


def find_key_row(driver, name):
    """Find the table row corresponding to a particular API key."""
    rows = driver.find_elements(By.CSS_SELECTOR, "#api-key-rows tr")

    for row in rows:
        cells = row.find_elements(By.TAG_NAME, "td")

        if cells and cells[0].text.strip() == name:
            return row

    return None


def key_status(driver, name):
    """Read the status displayed for an API key."""
    row = find_key_row(driver, name)

    if row is None:
        return None

    return row.find_elements(By.TAG_NAME, "td")[3].text.strip()


def create_key(driver, name):
    """Create an API key using the browser interface."""
    driver.find_element(By.ID, "api-key-name").send_keys(name)

    button = WebDriverWait(driver, 15).until(
        EC.element_to_be_clickable((By.ID, "api-key-create"))
    )

    button.send_keys(Keys.ENTER)

    try:
        WebDriverWait(driver, 15).until(
            EC.visibility_of_element_located(
                (By.ID, "api-key-secret-box")
            )
        )

    except TimeoutException as exc:
        feedback = driver.find_element(
            By.ID, "api-key-feedback"
        ).text.strip()

        rows_text = driver.find_element(
            By.ID, "api-key-rows"
        ).text

        current_name = driver.find_element(
            By.ID, "api-key-name"
        ).get_attribute("value")

        form_valid = driver.execute_script(
            "return document.getElementById('api-key-form').checkValidity();"
        )

        raise AssertionError(
            f"API key creation did not display the secret.\n"
            f"Current URL: {driver.current_url}\n"
            f"Feedback: {feedback!r}\n"
            f"Name field: {current_name!r}\n"
            f"Form valid: {form_valid}\n"
            f"Key present in table: {name in rows_text}"
        ) from exc

    WebDriverWait(driver, 15).until(
        lambda d: find_key_row(d, name)
    )


def open_revoke_dialog(driver, name):
    """Open the confirmation dialog for an existing API key."""
    row = find_key_row(driver, name)

    button = row.find_element(
        By.CSS_SELECTOR,
        "button[data-key-id]",
    )

    button.send_keys(Keys.ENTER)

    WebDriverWait(driver, 15).until(
        EC.visibility_of_element_located(
            (By.ID, "api-key-revoke-dialog")
        )
    )


def test_generate_api_key(test_key_name):
    driver = initialize_driver()

    try:
        open_profile(driver)
        create_key(driver, test_key_name)

        secret = driver.find_element(By.ID, "api-key-secret").text

        assert secret.startswith("ahk_")
        assert key_status(driver, test_key_name) == "Active"

        # Reloading must hide the original API key.
        driver.refresh()

        WebDriverWait(driver, 15).until(
            EC.element_to_be_clickable((By.ID, "api-key-create"))
        )

        assert not driver.find_element(
            By.ID, "api-key-secret-box"
        ).is_displayed()

        WebDriverWait(driver, 15).until(
            lambda d: key_status(d, test_key_name) == "Active"
        )

    finally:
        close_driver(driver)


def test_cancel_key_revocation(test_key_name):
    driver = initialize_driver()

    try:
        open_profile(driver)
        create_key(driver, test_key_name)

        open_revoke_dialog(driver, test_key_name)

        driver.find_element(
            By.CSS_SELECTOR,
            '#api-key-revoke-dialog button[value="cancel"]',
        ).click()

        WebDriverWait(driver, 15).until(
            EC.invisibility_of_element_located(
                (By.ID, "api-key-revoke-dialog")
            )
        )

        assert key_status(driver, test_key_name) == "Active"

    finally:
        close_driver(driver)


def test_confirm_key_revocation(test_key_name):
    driver = initialize_driver()

    try:
        open_profile(driver)
        create_key(driver, test_key_name)

        open_revoke_dialog(driver, test_key_name)

        driver.find_element(
            By.CSS_SELECTOR,
            '#api-key-revoke-dialog button[value="confirm"]',
        ).click()

        # Wait until JavaScript finishes updating the table.
        WebDriverWait(
            driver,
            15,
            ignored_exceptions=(StaleElementReferenceException,),
        ).until(
            lambda d: key_status(d, test_key_name) == "Revoked"
        )

        row = find_key_row(driver, test_key_name)

        assert not row.find_elements(
            By.CSS_SELECTOR,
            "button[data-key-id]",
        )

    finally:
        close_driver(driver)
