import time

from selenium.webdriver.common.by import By
from splent_framework.environment.host import get_host_for_selenium_testing
from splent_framework.selenium.common import close_driver, initialize_driver

from app import app, db
from app.features.auth.models import User
from app.features.auth.services import UserSessionService


def _ensure_user_with_extra_sessions(email: str = "selenium_sessions@example.com", password: str = "StrongPass123!"):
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

        s1 = service.create_session(user.id, "Mozilla/5.0 (iPhone) Safari/604.1", "198.51.100.81")
        s2 = service.create_session(user.id, "Mozilla/5.0 (Windows NT 10.0) Edge/131.0", "198.51.100.82")
        return s1.id, s2.id


def test_profile_sessions_ui_close_single_and_close_all_others():
    s1_id, s2_id = _ensure_user_with_extra_sessions()
    driver = initialize_driver()
    host = get_host_for_selenium_testing()

    try:
        driver.get(f"{host}/login")
        time.sleep(1)

        driver.find_element(By.NAME, "email").send_keys("selenium_sessions@example.com")
        driver.find_element(By.NAME, "password").send_keys("StrongPass123!")
        driver.find_element(By.CSS_SELECTOR, "form button[type='submit'], form input[type='submit']").click()
        time.sleep(1)

        driver.get(f"{host}/profile/sessions")
        time.sleep(1)

        page_source = driver.page_source
        assert "Safari on iPhone" in page_source
        assert "Edge on Windows" in page_source

        # Close individual session s1
        close_s1_btn = driver.find_element(
            By.CSS_SELECTOR,
            f"form[action$='/profile/sessions/{s1_id}/revoke'] button[type='submit']",
        )
        close_s1_btn.click()
        time.sleep(1)

        assert "Safari on iPhone" not in driver.page_source
        assert "Edge on Windows" in driver.page_source
        assert s2_id is not None

        # Close all remaining non-current sessions
        close_all_btn = driver.find_element(
            By.CSS_SELECTOR,
            "form[action$='/profile/sessions/revoke-others'] button[type='submit']",
        )
        close_all_btn.click()
        time.sleep(1)

        assert "Edge on Windows" not in driver.page_source
        assert "current" in driver.page_source.lower()
    finally:
        close_driver(driver)
