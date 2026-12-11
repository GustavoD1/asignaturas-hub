import pytest
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from app import app, db
from app.features.auth.models import User
from app.features.auth.services import UserSessionService
from tests.selenium_support import (
    close_driver,
    get_host_for_selenium_testing,
    initialize_driver,
)

pytestmark = pytest.mark.e2e


def _reset_selenium_password_user(
    email: str = "selenium_pw@example.com",
    password: str = "StrongPass123!",
) -> str:
    with app.app_context():
        user = User.query.filter_by(email=email).first()
        if not user:
            user = User(email=email)
            db.session.add(user)
        user.set_password(password)
        db.session.commit()

        service = UserSessionService()
        for existing in service.get_user_sessions(user.id):
            db.session.delete(existing)
        db.session.commit()

        extra = service.create_session(
            user.id,
            "Mozilla/5.0 (iPhone) Safari/604.1",
            "198.51.100.91",
        )
        return extra.device_info


def test_profile_change_password_ui_validation_and_session_revocation():
    extra_device = _reset_selenium_password_user()
    driver = initialize_driver()
    wait = WebDriverWait(driver, 10)
    host = get_host_for_selenium_testing()

    try:
        driver.get(f"{host}/login")

        email_input = wait.until(EC.presence_of_element_located((By.NAME, "email")))
        email_input.send_keys("selenium_pw@example.com")
        driver.find_element(By.NAME, "password").send_keys("StrongPass123!")
        driver.find_element(
            By.CSS_SELECTOR,
            "form button[type='submit'], form input[type='submit']",
        ).click()

        wait.until(EC.url_changes(f"{host}/login"))

        # Navigate from profile summary to change-password page
        driver.get(f"{host}/profile/summary")
        change_pw_link = wait.until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, "a[href$='/profile/change-password']"))
        )
        change_pw_link.click()

        wait.until(EC.presence_of_element_located((By.NAME, "current_password")))

        # 1. Submitting wrong current password shows an error and does not redirect away
        driver.find_element(By.NAME, "current_password").send_keys("WrongCurrentPass!")
        driver.find_element(By.NAME, "new_password").send_keys("NewStrongPass456!")
        driver.find_element(By.NAME, "confirm_password").send_keys("NewStrongPass456!")
        driver.find_element(
            By.CSS_SELECTOR,
            "form button[type='submit'], form input[type='submit']",
        ).click()

        wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, ".alert-danger, .invalid-feedback")))

        # 2. Submitting valid current password + matching confirmation succeeds
        curr_field = wait.until(EC.presence_of_element_located((By.NAME, "current_password")))
        curr_field.clear()
        curr_field.send_keys("StrongPass123!")

        new_field = driver.find_element(By.NAME, "new_password")
        new_field.clear()
        new_field.send_keys("NewStrongPass456!")

        confirm_field = driver.find_element(By.NAME, "confirm_password")
        confirm_field.clear()
        confirm_field.send_keys("NewStrongPass456!")

        driver.find_element(
            By.CSS_SELECTOR,
            "form button[type='submit'], form input[type='submit']",
        ).click()

        wait.until(EC.url_changes(f"{host}/profile/change-password"))

        # 3. Verify on /profile/sessions that current session stays logged in and the other session was closed
        driver.get(f"{host}/profile/sessions")
        wait.until(EC.presence_of_element_located((By.TAG_NAME, "table")))
        assert extra_device not in driver.page_source
        assert "current" in driver.page_source.lower()
    finally:
        close_driver(driver)
