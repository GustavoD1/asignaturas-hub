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


def _ensure_user_with_extra_sessions(
    email: str = "selenium_sessions@example.com",
    password: str = "StrongPass123!",
) -> tuple[int, str, int, str]:
    with app.app_context():
        user = User.query.filter_by(email=email).first()
        if not user:
            user = User(email=email)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()

        service = UserSessionService()
        for existing in service.get_user_sessions(user.id):
            db.session.delete(existing)
        db.session.commit()

        s1 = service.create_session(
            user.id,
            "Mozilla/5.0 (iPhone) Safari/604.1",
            "198.51.100.81",
        )
        s2 = service.create_session(
            user.id,
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0",
            "198.51.100.82",
        )
        return s1.id, s1.device_info, s2.id, s2.device_info


def test_profile_sessions_ui_close_single_and_close_all_others():
    s1_id, s1_device, s2_id, s2_device = _ensure_user_with_extra_sessions()
    driver = initialize_driver()
    wait = WebDriverWait(driver, 10)
    host = get_host_for_selenium_testing()

    try:
        driver.get(f"{host}/login")

        email_input = wait.until(EC.presence_of_element_located((By.NAME, "email")))
        email_input.send_keys("selenium_sessions@example.com")
        driver.find_element(By.NAME, "password").send_keys("StrongPass123!")
        driver.find_element(
            By.CSS_SELECTOR,
            "form button[type='submit'], form input[type='submit']",
        ).click()

        wait.until(EC.url_changes(f"{host}/login"))
        driver.get(f"{host}/profile/sessions")

        wait.until(
            EC.presence_of_element_located((By.CSS_SELECTOR, f"form[action$='/profile/sessions/{s1_id}/revoke']"))
        )
        assert s1_device in driver.page_source
        assert s2_device in driver.page_source

        # Close individual session s1
        close_s1_btn = driver.find_element(
            By.CSS_SELECTOR,
            f"form[action$='/profile/sessions/{s1_id}/revoke'] button[type='submit']",
        )
        close_s1_btn.click()

        wait.until(
            EC.invisibility_of_element_located((By.CSS_SELECTOR, f"form[action$='/profile/sessions/{s1_id}/revoke']"))
        )
        assert s1_device not in driver.page_source
        assert s2_device in driver.page_source

        # Close all remaining non-current sessions
        close_all_btn = wait.until(
            EC.element_to_be_clickable(
                (
                    By.CSS_SELECTOR,
                    "form[action$='/profile/sessions/revoke-others'] button[type='submit']",
                )
            )
        )
        close_all_btn.click()

        wait.until(
            EC.invisibility_of_element_located((By.CSS_SELECTOR, f"form[action$='/profile/sessions/{s2_id}/revoke']"))
        )
        assert s2_device not in driver.page_source
        assert "current" in driver.page_source.lower()
    finally:
        close_driver(driver)
