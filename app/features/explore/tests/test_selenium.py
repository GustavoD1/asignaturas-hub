"""Browser-driven end-to-end tests for the explore page.

Runs against the live app and the selenium grid started by
``docker compose -f docker/docker-compose.dev.yml up``, so it uses the
seeded development database rather than the test database. Run with::

    rosemary test explore --e2e

Note on request sequencing. The result list is rendered client side by
``app/features/explore/assets/js/scripts.js``, which fires one POST /explore
per filter event (input or change). The client keeps a single in-flight
request and aborts it (via an AbortController) whenever a new event starts
another one, so only the response to the latest query can repaint the list.
Typing "file7" still issues five requests, but the superseded ones are
cancelled and the page settles on the result of the full query.
"""

from urllib.parse import urlsplit

import pytest
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

from app.features.dataset.models import PublicationType
from tests.selenium_support import close_driver, get_host_for_selenium_testing, initialize_driver

pytestmark = pytest.mark.e2e

# Seeded development data. Every seeded dataset is synchronized, so all of
# them are searchable.
SEEDED_DATASET_TITLES = {
    "Sample dataset 1",
    "Sample dataset 2",
    "Sample dataset 3",
    "Sample dataset 4",
    "DEMO (DOI ficticio): Asignaturas de Ingeniería del Software - US",
}
SEEDED_DATASET_COUNT = len(SEEDED_DATASET_TITLES)

# "file7.uvl" is the only seeded UVL file whose name contains "file7", and it
# belongs to "Sample dataset 3", so this query matches exactly one dataset.
NARROWING_QUERY = "file7"
NARROWING_QUERY_TITLE = "Sample dataset 3"
UNMATCHED_QUERY = "nonexistentquery"

RESULT_CARDS = (By.CSS_SELECTOR, "#results > div")


def expected_counter_text(count):
    return f"{count} dataset found" if count == 1 else f"{count} datasets found"


def wait_for_results(driver, count):
    """Wait until the page reports ``count`` results and return the cards."""
    WebDriverWait(driver, 20).until(
        EC.text_to_be_present_in_element((By.ID, "results_number"), expected_counter_text(count))
    )
    cards = driver.find_elements(*RESULT_CARDS)
    # Guard against a slower in-flight request repainting the list after the
    # counter matched: the two must agree at assertion time.
    assert driver.find_element(By.ID, "results_number").text == expected_counter_text(count)
    assert len(cards) == count
    return cards


def card_titles(cards):
    return {card.find_element(By.CSS_SELECTOR, "h3 a").text.strip() for card in cards}


def open_explore(driver, host, query=""):
    suffix = f"?query={query}" if query else ""
    driver.get(f"{host}/explore{suffix}")
    WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.ID, "query")))


def test_explore_page_offers_the_whole_search_form():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        open_explore(driver, host)

        # Not driver.title: base_template.html hardcodes the <title> and never
        # renders the per-page {% block title %}.
        assert driver.find_element(By.CSS_SELECTOR, "h1").text.strip() == "Explore"

        # The search posts JSON back to /explore, so the token it reads has to
        # be on the page.
        assert driver.find_element(By.ID, "csrf_token").get_attribute("value")

        assert driver.find_element(By.ID, "query").get_attribute("autofocus") is not None
        assert driver.find_element(By.ID, "clear-filters").is_displayed()

        sorting = driver.find_elements(By.CSS_SELECTOR, 'input[name="sorting"]')
        assert [option.get_attribute("value") for option in sorting] == ["relevance", "newest", "oldest"]
        assert sorting[0].is_selected(), "text searches should default to relevance"
    finally:
        close_driver(driver)


def test_publication_type_filter_offers_every_publication_type_the_app_knows():
    """The option values feed straight into the repository filter.

    ``ExploreRepository.filter`` matches an option against
    ``PublicationType.value.lower()``. A value the enum does not carry silently
    filters nothing, so the two lists have to stay in step.
    """
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        open_explore(driver, host)

        options = Select(driver.find_element(By.ID, "publication_type")).options
        values = [option.get_attribute("value") for option in options]

        assert values[0] == "any", "the unfiltered option should come first"
        assert set(values[1:]) == {publication_type.value.lower() for publication_type in PublicationType}
    finally:
        close_driver(driver)


def test_explore_lists_every_synchronized_dataset_by_default():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        open_explore(driver, host)

        cards = wait_for_results(driver, SEEDED_DATASET_COUNT)
        assert card_titles(cards) == SEEDED_DATASET_TITLES
    finally:
        close_driver(driver)


def test_typing_a_query_narrows_the_visible_results():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        open_explore(driver, host)
        wait_for_results(driver, SEEDED_DATASET_COUNT)

        driver.find_element(By.ID, "query").send_keys(NARROWING_QUERY)

        cards = wait_for_results(driver, 1)
        assert card_titles(cards) == {NARROWING_QUERY_TITLE}
    finally:
        close_driver(driver)


def test_a_query_without_matches_shows_the_not_found_panel():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        open_explore(driver, host)
        wait_for_results(driver, SEEDED_DATASET_COUNT)

        not_found = driver.find_element(By.ID, "results_not_found")
        assert not not_found.is_displayed()

        driver.find_element(By.ID, "query").send_keys(UNMATCHED_QUERY)

        wait_for_results(driver, 0)
        WebDriverWait(driver, 15).until(EC.visibility_of(not_found))
        assert "We have not found any datasets" in not_found.text
    finally:
        close_driver(driver)


def test_clearing_the_filters_restores_the_full_result_list():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        open_explore(driver, host)
        wait_for_results(driver, SEEDED_DATASET_COUNT)

        query_input = driver.find_element(By.ID, "query")
        query_input.send_keys(NARROWING_QUERY)
        wait_for_results(driver, 1)

        driver.find_element(By.ID, "clear-filters").click()

        cards = wait_for_results(driver, SEEDED_DATASET_COUNT)
        assert card_titles(cards) == SEEDED_DATASET_TITLES
        assert query_input.get_attribute("value") == ""
    finally:
        close_driver(driver)


def test_filtering_by_a_publication_type_nobody_uses_empties_the_result_list():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        open_explore(driver, host)
        wait_for_results(driver, SEEDED_DATASET_COUNT)

        publication_type = Select(driver.find_element(By.ID, "publication_type"))

        # No seeded dataset is a book.
        publication_type.select_by_value("book")
        wait_for_results(driver, 0)

        # Every seeded dataset is a data management plan.
        publication_type.select_by_value("datamanagementplan")
        cards = wait_for_results(driver, SEEDED_DATASET_COUNT)
        assert card_titles(cards) == SEEDED_DATASET_TITLES
    finally:
        close_driver(driver)


def test_a_query_in_the_url_prefills_the_search_box_and_filters_the_results():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        open_explore(driver, host, query=NARROWING_QUERY)

        assert driver.find_element(By.ID, "query").get_attribute("value") == NARROWING_QUERY

        cards = wait_for_results(driver, 1)
        assert card_titles(cards) == {NARROWING_QUERY_TITLE}
    finally:
        close_driver(driver)


def test_a_result_card_links_to_the_dataset_and_to_its_download():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        open_explore(driver, host, query=NARROWING_QUERY)

        card = wait_for_results(driver, 1)[0]

        title_link = card.find_element(By.CSS_SELECTOR, "h3 a")
        assert "/doi/" in title_link.get_attribute("href")

        download_links = [
            link
            for link in card.find_elements(By.CSS_SELECTOR, "a[href]")
            if urlsplit(link.get_attribute("href")).path.startswith("/dataset/download/")
        ]
        assert len(download_links) == 1
        assert "Download" in download_links[0].text
    finally:
        close_driver(driver)


def test_dataset_card_renders_metadata_as_text():
    driver = initialize_driver()
    try:
        open_explore(driver, get_host_for_selenium_testing())
        result = driver.execute_script("""
            const marker = '<b>Untrusted metadata</b>';
            const card = buildDatasetCard({
                title: marker,
                description: marker,
                publication_type: marker,
                created_at: "2026-12-10T10:00:00",
                authors: [{name: marker, affiliation: marker, orcid: marker}],
                tags: [marker],
                url: "/doi/10.1234/example/",
                download: "/dataset/download/1",
                total_size_in_human_format: marker
            });
            return {
                title: card.querySelector(".dataset-title").textContent,
                description: card.querySelector(".dataset-description").textContent,
                publication: card.querySelector(".dataset-publication").textContent,
                authors: card.querySelector(".dataset-authors").textContent,
                tags: card.querySelector(".dataset-tags").textContent,
                actions: card.querySelector(".dataset-actions").textContent,
                injectedElements: card.querySelectorAll("b").length,
                inlineHandlers: card.querySelectorAll("[onclick]").length
            };
            """)
        marker = "<b>Untrusted metadata</b>"
        assert result["title"] == marker
        assert result["description"] == marker
        assert result["publication"] == marker
        assert result["authors"] == f"{marker} ({marker}) ({marker})"
        assert result["tags"] == marker
        assert marker in result["actions"]
        assert result["injectedElements"] == 0
        assert result["inlineHandlers"] == 0
    finally:
        close_driver(driver)


def test_dataset_card_rejects_unsafe_urls():
    driver = initialize_driver()
    try:
        open_explore(driver, get_host_for_selenium_testing())
        result = driver.execute_script("""
            const card = buildDatasetCard({
                title: "Test dataset",
                description: "",
                publication_type: "None",
                created_at: "2026-12-10T10:00:00",
                authors: [],
                tags: [],
                url: "javascript:void(0)",
                download: "data:text/html,test"
            });
            return {
                links: card.querySelectorAll("a").length,
                title: card.querySelector(".dataset-title").textContent,
                actions: card.querySelector(".dataset-actions").textContent,
                validRelativeUrl: safeDatasetUrl("/dataset/download/1"),
                validHttpsUrl: safeDatasetUrl("https://example.com/dataset"),
                invalidUrl: safeDatasetUrl("http://[")
            };
            """)
        assert result["links"] == 0
        assert result["title"] == "Test dataset"
        assert "not available" in result["actions"]
        assert result["validRelativeUrl"] == "/dataset/download/1"
        assert result["validHttpsUrl"] == "https://example.com/dataset"
        assert result["invalidUrl"] is None
    finally:
        close_driver(driver)


def test_dataset_card_tag_click_preserves_literal_query():
    driver = initialize_driver()
    try:
        open_explore(driver, get_host_for_selenium_testing())
        result = driver.execute_script("""
            const tag = "O'Reilly <b>tag</b>";
            const card = buildDatasetCard({
                title: "Test dataset",
                description: "",
                publication_type: "None",
                created_at: "2026-12-10T10:00:00",
                authors: [],
                tags: [tag]
            });
            card.querySelector(".dataset-tags .badge").click();
            return document.getElementById("query").value;
            """)
        assert result == "O'Reilly <b>tag</b>"
    finally:
        close_driver(driver)


def test_asignatura_result_card_links_to_detail_and_download():
    driver = initialize_driver()
    try:
        open_explore(driver, get_host_for_selenium_testing())
        cards = wait_for_results(driver, SEEDED_DATASET_COUNT)
        card = next(
            card
            for card in cards
            if card.find_element(By.CSS_SELECTOR, "h3 a").text.strip()
            == "DEMO (DOI ficticio): Asignaturas de Ingeniería del Software - US"
        )
        title_link = card.find_element(By.CSS_SELECTOR, "h3 a")
        assert urlsplit(title_link.get_attribute("href")).path in {
            "/doi/10.1234/demo-asignaturas-ingenieria-software-us/",
            "/10.1234/demo-asignaturas-ingenieria-software-us/",
        }
        download_links = [
            link
            for link in card.find_elements(By.CSS_SELECTOR, "a[href]")
            if urlsplit(link.get_attribute("href")).path.startswith("/asignatura/download/")
        ]
        assert len(download_links) == 1
        assert "Download" in download_links[0].text
    finally:
        close_driver(driver)


def test_search_highlights_and_facets_are_rendered_safely():
    driver = initialize_driver()
    try:
        open_explore(driver, get_host_for_selenium_testing())
        result = driver.execute_script("""
            const marker = '<b>Untrusted</b>';
            const card = buildDatasetCard({
                title: 'Search result',
                highlight: [{text: marker, match: true}, {text: ' match', match: false}],
            });
            renderValues(document.getElementById("tag-counts"), [{value: marker, count: 2}]);
            const tagOption = document.querySelector("#tag-counts option");
            const snippet = card.querySelector(".dataset-highlight");
            return {
                snippet: snippet.textContent,
                highlightedText: snippet.querySelector("mark").textContent,
                injectedElements: snippet.querySelectorAll("b").length,
                label: tagOption.label,
            };
            """)
        assert result == {
            "snippet": "<b>Untrusted</b> match",
            "highlightedText": "<b>Untrusted</b>",
            "injectedElements": 0,
            "label": "<b>Untrusted</b> (2)",
        }
        tag = driver.find_element(By.ID, "tag-filter")
        tag.send_keys("absent-exact-tag")
        wait_for_results(driver, 0)
        driver.find_element(By.ID, "clear-filters").click()
        wait_for_results(driver, SEEDED_DATASET_COUNT)
        assert tag.get_attribute("value") == ""
    finally:
        close_driver(driver)
