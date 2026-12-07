"""Regression tests for the page/JSON routes in website/views.py.

The smoke tests are parametrised over app.url_map, so a newly added parameterless GET route is picked up
automatically (and must either render or redirect to a known target).
"""
import html
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse

import pytest

from conftest import TEST_PASSWORD, create_user, login
from website import create_app, db, models, views

REPO_STATIC = Path(__file__).resolve().parent.parent / "website" / "static"

# Built only to read the URL map at collection time; it never touches a database.
_ROUTE_APP = create_app(test_config={"TESTING": True, "SECRET_KEY": "x", "SQLALCHEMY_DATABASE_URI": "sqlite://"})

# Covered by the auth tests (and need query-string state), so they are left out of the smoke net here.
SMOKE_EXCLUDED = {"/logout", "/verify_code", "/reset_password"}

# Parameterless GET routes that are reachable without logging in. Every other parameterless GET route is
# expected to redirect anonymous users to /login, so a new route defaults to "protected".
PUBLIC_GET_ROUTES = {"/login", "/sign-up", "/forgot_password"}


def _parameterless_get_routes():
    paths = set()
    for rule in _ROUTE_APP.url_map.iter_rules():
        if rule.endpoint == "static" or rule.arguments or "GET" not in rule.methods:
            continue
        paths.add(rule.rule)
    return sorted(paths - SMOKE_EXCLUDED)


ALL_GET_ROUTES = _parameterless_get_routes()
PROTECTED_GET_ROUTES = [p for p in ALL_GET_ROUTES if p not in PUBLIC_GET_ROUTES]

# Expected redirects for a logged-in user; any route not listed must answer 200.
REDIRECTS_WITHOUT_DETAILS = {
    "/recommendation_page": "/details",
    "/updateDetails": "/details",
    "/preferences": "/details",
}
REDIRECTS_WITH_DETAILS = {
    "/preferences": "/updateDetails",
    "/details": "/updateDetails",
}


def _location_path(resp):
    return urlparse(resp.headers["Location"]).path


def _text(resp):
    return resp.get_data(as_text=True)


def _details(app, user_id):
    with app.app_context():
        return models.userDetails.query.filter_by(user_id=user_id).all()


def _user(app, user_id):
    with app.app_context():
        return db.session.get(models.User, user_id)


# --------------------------------------------------------------------------------------------------------------
# Route inventory / anonymous access
# --------------------------------------------------------------------------------------------------------------

def test_route_inventory_is_sane():
    assert "/" in ALL_GET_ROUTES
    assert "/maps" in PROTECTED_GET_ROUTES
    # Every hand-listed public route must still exist, otherwise the list is stale.
    assert PUBLIC_GET_ROUTES <= set(ALL_GET_ROUTES)


# (rule, method) pairs the parameterless-GET smoke net cannot reach, each with the test(s) that cover it.
ROUTES_COVERED_BY_DEDICATED_TESTS = {
    ("/jobDetails/<int:id>", "GET"): "test_job_details_*",
    ("/keyword_details/<keyword>", "GET"): "test_keyword_details_*",
    ("/map_frame/<kind>", "GET"): "test_map_frame_*",
    ("/logout", "GET"): "test_auth.py::test_logout_*",
    ("/verify_code", "GET"): "test_auth.py::test_password_reset_pages_render",
    ("/reset_password", "GET"): "test_auth.py::test_password_reset_pages_render",
    ("/chat", "POST"): "test_chat_*",
    ("/details", "POST"): "test_details_post_*",
    ("/forgot_password", "POST"): "test_auth.py::test_forgot_password_*",
    ("/login", "POST"): "test_auth.py::test_login_*",
    ("/profile", "POST"): "test_logged_in_post_smoke",
    ("/reset_password", "POST"): "test_auth.py::test_reset_password_* / test_csrf.py",
    ("/show_details", "POST"): "test_logged_in_post_smoke",
    ("/sign-up", "POST"): "test_auth.py::test_sign_up_*",
    ("/updateDetails", "POST"): "test_update_details_post_*",
    ("/update_profile", "POST"): "test_update_profile_* / test_anonymous_post_requires_login",
    ("/update_profilePic", "POST"): "test_auth.py::test_update_profile_pic_*",
    ("/update_social_links", "POST"): "test_update_social_links_* / test_anonymous_post_requires_login",
    ("/verify_code", "POST"): "test_auth.py::test_verify_code_* / test_csrf.py",
}


def test_every_route_is_covered_by_smoke_net_or_dedicated_test():
    # The smoke net only sees parameterless GET routes. A new parameterised or POST endpoint must get its own
    # test and be listed in ROUTES_COVERED_BY_DEDICATED_TESTS, otherwise a 500 in it would go unnoticed.
    actual = set()
    for rule in _ROUTE_APP.url_map.iter_rules():
        if rule.endpoint == "static":
            continue
        for method in rule.methods - {"HEAD", "OPTIONS"}:
            actual.add((rule.rule, method))
    smoke = {(path, "GET") for path in ALL_GET_ROUTES}
    uncovered = actual - smoke - set(ROUTES_COVERED_BY_DEDICATED_TESTS)
    stale = set(ROUTES_COVERED_BY_DEDICATED_TESTS) - actual
    assert not uncovered, f"routes without a test (add one and list it): {sorted(uncovered)}"
    assert not stale, f"listed routes that no longer exist: {sorted(stale)}"


@pytest.mark.parametrize("path, marker", [
    ("/profile", "<h4>Test User</h4>"),
    ("/show_details", None),
])
def test_logged_in_post_smoke(auth_client, path, marker):
    # These endpoints accept POST but treat it like GET.
    resp = auth_client.post(path, data={})
    assert resp.status_code == 200
    if marker:
        assert marker in _text(resp)
    else:
        assert resp.get_json() == []


@pytest.mark.parametrize("path", PROTECTED_GET_ROUTES)
def test_anonymous_get_protected_route_redirects_to_login(client, path):
    resp = client.get(path)
    assert resp.status_code == 302
    assert _location_path(resp) == "/login"


@pytest.mark.parametrize("path", ["/keyword_details/python", "/jobDetails/1"])
def test_anonymous_get_parameterised_route_redirects_to_login(client, path):
    resp = client.get(path)
    assert resp.status_code == 302
    assert _location_path(resp) == "/login"


@pytest.mark.parametrize("path, kwargs", [
    ("/update_profile", {"data": {"firstName": "X", "lastName": "Y", "email": "x@example.com",
                                  "phoneNum": "1", "address": "a"}}),
    ("/update_social_links", {"data": {"github": "https://github.com/x"}}),
    ("/chat", {"json": {"message": "hello"}}),
])
def test_anonymous_post_requires_login(app, client, user_id, path, kwargs):
    resp = client.post(path, **kwargs)
    assert resp.status_code == 302
    assert _location_path(resp) == "/login"
    user = _user(app, user_id)
    assert (user.firstName, user.email, user.github) == ("Test", "user@example.com", None)


@pytest.mark.parametrize("path", ["/try", "/tryForm", "/mencuba", "/element", "/leftSidebar"])
def test_scratch_routes_are_gone(auth_client, path):
    assert auth_client.get(path).status_code in (404, 405)
    assert auth_client.post(path).status_code in (404, 405)


@pytest.mark.parametrize("path", sorted(PUBLIC_GET_ROUTES))
def test_anonymous_get_public_route_renders(client, path):
    resp = client.get(path)
    assert resp.status_code == 200
    assert "<html" in _text(resp).lower()


# --------------------------------------------------------------------------------------------------------------
# Logged-in smoke net over every parameterless GET route
# --------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("path", ALL_GET_ROUTES)
def test_logged_in_smoke_without_details(auth_client, path):
    resp = auth_client.get(path)
    assert resp.status_code != 500
    if path in REDIRECTS_WITHOUT_DETAILS:
        assert resp.status_code == 302
        assert _location_path(resp) == REDIRECTS_WITHOUT_DETAILS[path]
    else:
        assert resp.status_code == 200, f"{path} -> {resp.status_code} {resp.headers.get('Location', '')}"


@pytest.mark.parametrize("path", ALL_GET_ROUTES)
def test_logged_in_smoke_with_details(details_client, path):
    resp = details_client.get(path)
    assert resp.status_code != 500
    if path in REDIRECTS_WITH_DETAILS:
        assert resp.status_code == 302
        assert _location_path(resp) == REDIRECTS_WITH_DETAILS[path]
    else:
        assert resp.status_code == 200, f"{path} -> {resp.status_code} {resp.headers.get('Location', '')}"


# --------------------------------------------------------------------------------------------------------------
# Dashboard
# --------------------------------------------------------------------------------------------------------------

def test_dashboard_renders_fixture_data(app, auth_client):
    with app.app_context():
        total, counts = views.keyword_counts()
        top_keyword = counts.iloc[0]["Keyword"]
        top_group = views.tableJobsFunc()[0][0]
        top_rule = views.dashAssociationRules()

    resp = auth_client.get("/")
    body = _text(resp)
    assert resp.status_code == 200
    assert "DASHBOARD" in body
    assert "Top Trending IT Skills" in body
    assert f"# ({total} total jobs)" in body
    labels = json.loads(re.search(r"const labels = (\[.*?\]);", body).group(1))
    assert labels[0] == top_keyword
    assert f"<td>{html.escape(top_group)}</td>" in body
    assert top_rule, "fixture association rules should not be empty"
    assert "frozenset" not in body.split("keywords-table", 1)[1].split("</table>", 1)[0]
    assert re.search(r'id="avgLowSalary">RM\d+\.\d{2}<', body)


def test_dashboard_network_graph_renders_valid_plotly_json(auth_client):
    # Guards the plotly 7 rename (titlefont/titleside -> title.font/title.side): the figure must build and render.
    body = _text(auth_client.get("/"))
    graph = json.loads(re.search(r"var graphJSON = (.*?);\n", body).group(1))
    edges, nodes = graph["data"]
    assert nodes["marker"]["colorbar"]["title"] == {"text": "Node Connections", "side": "right"}
    assert graph["layout"]["title"]["text"] == "Relationships Between skills in Frequent Itemsets"
    assert len(nodes["text"]) > 0
    assert 'id="graph"' in body


def test_dashboard_writes_wordcloud_to_tmp_static_not_repo(app, auth_client):
    repo_wordcloud = REPO_STATIC / "wordcloud.png"
    before = repo_wordcloud.stat().st_mtime_ns if repo_wordcloud.exists() else None

    assert auth_client.get("/").status_code == 200

    generated = Path(app.static_folder) / "wordcloud.png"
    assert generated.is_file() and generated.stat().st_size > 0
    assert generated.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert Path(app.static_folder).resolve() != REPO_STATIC.resolve()
    after = repo_wordcloud.stat().st_mtime_ns if repo_wordcloud.exists() else None
    assert before == after


# --------------------------------------------------------------------------------------------------------------
# Preferences: /details, /show_details, /updateDetails, /preferences
# --------------------------------------------------------------------------------------------------------------

DETAILS_FORM = {
    "fieldOfStudy": "Computer Science",
    "quali": "Degree",
    "location": "Selangor",
    "yearsOfExp": "3",
    "employmentType": "Full time",
    "skills": ["Python", "SQL"],
    "dataSubclass": ["Developers/Programmers", "Security"],
    "dataRole": ["software-engineer", "", "programmer"],
}


def _option(value):
    value = html.escape(value)
    return re.compile(rf'<option[^>]*value="{re.escape(value)}">{re.escape(value)}</option>')


def test_details_get_lists_fixture_options(app, auth_client, sample_job):
    body = _text(auth_client.get("/details"))
    assert _option(sample_job["subclass_description"]).search(body)
    assert _option(sample_job["role"]).search(body)
    assert _option(sample_job["keyword"].split(",")[0].strip()).search(body)
    assert not _option("zzz-not-a-fixture-value").search(body)


def test_details_post_saves_merged_strings(app, auth_client, user_id):
    resp = auth_client.post("/details", data=DETAILS_FORM)
    assert resp.status_code == 302 and _location_path(resp) == "/updateDetails"  # Post/Redirect/Get
    assert "Details Added!" in _text(auth_client.get("/updateDetails"))

    rows = _details(app, user_id)
    assert len(rows) == 1
    row = rows[0]
    assert row.skills == "Python, SQL"
    assert row.category == "Developers/Programmers, Security"
    assert row.role == "software-engineer, programmer"
    assert row.location == "Selangor"
    assert row.employmentType == "Full time"
    assert row.qualification == "Degree"
    assert row.fieldOfStudy == "Computer Science"
    assert row.yearsOfExp == 3


def test_details_post_empty_multiselects_and_other_qualification(app, auth_client, user_id):
    form = dict(DETAILS_FORM, skills=[""], dataSubclass=[""], dataRole=["", ""], quali="null",
                **{"other-quali": "Certificate"})
    assert auth_client.post("/details", data=form).status_code == 302

    row = _details(app, user_id)[0]
    assert row.skills == ""
    assert row.category == ""
    assert row.role == ""
    assert row.qualification == "Certificate"


def test_details_post_without_multiselect_fields(app, auth_client, user_id):
    form = {k: v for k, v in DETAILS_FORM.items() if k not in ("skills", "dataSubclass", "dataRole")}
    assert auth_client.post("/details", data=form).status_code == 302
    row = _details(app, user_id)[0]
    assert (row.skills, row.category, row.role) == ("", "", "")


@pytest.mark.parametrize("value", ["", "abc", "2.5"])
def test_details_post_non_integer_years_of_experience_stored_as_null(app, auth_client, user_id, value):
    assert auth_client.post("/details", data=dict(DETAILS_FORM, yearsOfExp=value)).status_code == 302
    assert _details(app, user_id)[0].yearsOfExp is None


def test_details_cannot_create_a_second_preferences_row(app, auth_client, user_id):
    assert auth_client.post("/details", data=DETAILS_FORM).status_code == 302
    # A browser refresh / second submit must not add another row; editing goes through /updateDetails.
    resp = auth_client.post("/details", data=dict(DETAILS_FORM, location="Penang"))
    assert resp.status_code == 302 and _location_path(resp) == "/updateDetails"
    rows = _details(app, user_id)
    assert len(rows) == 1 and rows[0].location == "Selangor"


def test_show_details_returns_lowercased_json(auth_client):
    auth_client.post("/details", data=DETAILS_FORM)
    resp = auth_client.get("/show_details")
    assert resp.status_code == 200
    assert resp.get_json() == [{
        "skills": "python, sql",
        "location": "selangor",
        "employment_type": "full time",
        "role": "software-engineer, programmer",
        "subclass_description": "developers/programmers, security",
    }]


def test_show_details_without_details_is_empty_list(auth_client):
    resp = auth_client.get("/show_details")
    assert resp.status_code == 200
    assert resp.get_json() == []


def test_update_details_get_without_details_redirects_to_details(auth_client):
    resp = auth_client.get("/updateDetails")
    assert resp.status_code == 302
    assert _location_path(resp) == "/details"


def test_update_details_post_without_details_redirects_and_creates_nothing(app, auth_client, user_id):
    resp = auth_client.post("/updateDetails", data=DETAILS_FORM)
    assert resp.status_code == 302
    assert _location_path(resp) == "/details"
    assert _details(app, user_id) == []


def test_update_details_get_prefills_saved_values(details_client):
    resp = details_client.get("/updateDetails")
    assert resp.status_code == 200
    assert 'value="Computer Science"' in _text(resp)


def test_update_details_post_updates_existing_row(app, details_client, user_id):
    form = dict(DETAILS_FORM, skills=["java", "kotlin"], yearsOfExp="7", location="Penang")
    resp = details_client.post("/updateDetails", data=form)
    assert resp.status_code == 302 and _location_path(resp) == "/updateDetails"  # Post/Redirect/Get
    assert "Details Updated!" in _text(details_client.get("/updateDetails"))

    rows = _details(app, user_id)
    assert len(rows) == 1
    assert rows[0].skills == "java, kotlin"
    assert rows[0].yearsOfExp == 7
    assert rows[0].location == "Penang"
    assert rows[0].role == "software-engineer, programmer"


def test_preferences_redirects_to_details_then_update_details(auth_client):
    resp = auth_client.get("/preferences")
    assert resp.status_code == 302 and _location_path(resp) == "/details"

    auth_client.post("/details", data=DETAILS_FORM)
    resp = auth_client.get("/preferences")
    assert resp.status_code == 302 and _location_path(resp) == "/updateDetails"


def test_preferences_with_all_empty_details_goes_to_update_details(auth_client):
    # Current behaviour: the "all attributes empty" branch in preferences() is unreachable because vars() also
    # contains id/_sa_instance_state, which are always truthy. Asserted as-is.
    auth_client.post("/details", data={"skills": [""], "dataSubclass": [""], "dataRole": [""]})
    resp = auth_client.get("/preferences")
    assert resp.status_code == 302 and _location_path(resp) == "/updateDetails"


# --------------------------------------------------------------------------------------------------------------
# Profile
# --------------------------------------------------------------------------------------------------------------

def test_profile_without_details_shows_name(auth_client):
    resp = auth_client.get("/profile")
    body = _text(resp)
    assert resp.status_code == 200
    assert "<h4>Test User</h4>" in body
    assert 'value="user@example.com"' in body


def test_profile_does_not_expose_password_hash(app, auth_client, user_id):
    stored_hash = _user(app, user_id).password
    body = _text(auth_client.get("/profile"))
    assert stored_hash not in body
    assert "scrypt:" not in body


def test_profile_with_details_lists_roles_and_categories(details_client, sample_job):
    body = _text(details_client.get("/profile"))
    assert "<h4>Test User</h4>" in body
    assert f"<small>{html.escape(sample_job['role'])}</small>" in body
    assert f"<small>{html.escape(sample_job['subclass_description'])}</small>" in body


def test_update_profile_updates_user_fields(app, auth_client, user_id):
    resp = auth_client.post("/update_profile", data={
        "firstName": "Alice", "lastName": "Tan", "email": "alice@example.com",
        "phoneNum": "0199999999", "address": "2 New Road"})
    assert resp.status_code == 302 and _location_path(resp) == "/profile"

    user = _user(app, user_id)
    assert (user.firstName, user.lastName, user.email, user.phoneNum, user.address) == (
        "Alice", "Tan", "alice@example.com", "0199999999", "2 New Road")
    assert "<h4>Alice Tan</h4>" in _text(auth_client.get("/profile"))


def test_update_profile_duplicate_email_is_rolled_back(app, auth_client, user_id):
    create_user(app, email="other@example.com")
    resp = auth_client.post("/update_profile", data={
        "firstName": "Alice", "lastName": "Tan", "email": "other@example.com",
        "phoneNum": "1", "address": "x"})
    assert resp.status_code == 302
    with auth_client.session_transaction() as sess:
        assert ("danger", "Error updating profile.") in sess.get("_flashes", [])
    user = _user(app, user_id)
    assert user.email == "user@example.com"
    assert user.firstName == "Test"


def test_user_data_is_isolated_between_accounts(app, details_client, user_id, sample_job):
    original_prefs = details_client.get("/show_details").get_json()
    assert len(original_prefs) == 1

    other_id = create_user(app, email="other@example.com", first_name="Other", last_name="Person")
    other = app.test_client()
    assert login(other, email="other@example.com").status_code == 302

    assert other.get("/show_details").get_json() == []
    assert "<h4>Other Person</h4>" in _text(other.get("/profile"))
    assert "Test User" not in _text(other.get("/profile"))
    assert other.get("/updateDetails").status_code == 302  # the first user's row is not offered for editing

    other.post("/details", data=DETAILS_FORM)
    other.post("/updateDetails", data=dict(DETAILS_FORM, location="Penang"))
    other.post("/update_profile", data={"firstName": "Changed", "lastName": "Name", "email": "other2@example.com",
                                        "phoneNum": "1", "address": "a"})

    assert details_client.get("/show_details").get_json() == original_prefs
    assert [d.location for d in _details(app, user_id)] == [sample_job["states"]]
    assert [d.location for d in _details(app, other_id)] == ["Penang"]
    me = _user(app, user_id)
    assert (me.firstName, me.email) == ("Test", "user@example.com")


def test_update_social_links_updates_user_fields(app, auth_client, user_id):
    links = {"github": "https://github.com/alice", "x": "https://x.com/alice", "instagram": "alice_ig",
             "facebook": "alice.fb", "linkedin": "https://linkedin.com/in/alice"}
    resp = auth_client.post("/update_social_links", data=links)
    assert resp.status_code == 302 and _location_path(resp) == "/profile"

    user = _user(app, user_id)
    assert {k: getattr(user, k) for k in links} == links
    assert "https://github.com/alice" in _text(auth_client.get("/profile"))


# --------------------------------------------------------------------------------------------------------------
# Keyword / job detail pages
# --------------------------------------------------------------------------------------------------------------

def _single_antecedent_keyword(app):
    with app.app_context():
        for (ant,) in db.session.query(models.AssociationRules.antecedents).order_by(models.AssociationRules.id):
            m = re.fullmatch(r"frozenset\(\{'([^',]+)'\}\)", ant or "")
            if m:
                return m.group(1)
    pytest.fail("fixture association rules have no single-keyword antecedent")


def test_keyword_details_known_keyword(app, auth_client):
    keyword = _single_antecedent_keyword(app)
    with app.app_context():
        consequents = [r.consequents for r in models.AssociationRules.query.filter_by(
            antecedents=f"frozenset({{'{keyword}'}})")]
    first_consequent = consequents[0].replace("frozenset({", "").replace("})", "").replace("'", "").split(", ")[0]

    resp = auth_client.get(f"/keyword_details/{keyword}")
    body = _text(resp)
    assert resp.status_code == 200
    assert f"Details for Keyword: {keyword}" in body
    assert f">{first_consequent} (" in body
    assert "frozenset" not in body


def test_keyword_details_unknown_keyword_shows_error_page(auth_client):
    # Current behaviour: 200 with the generic error page (not a 404).
    resp = auth_client.get("/keyword_details/zzz-no-such-keyword")
    body = _text(resp)
    assert resp.status_code == 200
    assert "No association rules found for the specified keyword." in body
    assert "No details found for the keyword: zzz-no-such-keyword" in body


@pytest.mark.parametrize("client_fixture", ["auth_client", "details_client"])
def test_job_details_existing_job(request, app, sample_job, client_fixture):
    client = request.getfixturevalue(client_fixture)
    with app.app_context():
        job = db.session.get(models.JobDetail, sample_job["id"])
        title, company = job.job_title, job.company_name

    resp = client.get(f"/jobDetails/{sample_job['id']}")
    body = _text(resp)
    assert resp.status_code == 200
    assert f"<h2>{html.escape(title)}</h2>" in body
    assert html.escape(company) in body


def test_job_details_missing_id_is_404(auth_client):
    assert auth_client.get("/jobDetails/99999999").status_code == 404


# --------------------------------------------------------------------------------------------------------------
# Maps
# --------------------------------------------------------------------------------------------------------------

TINY_GEOJSON = {
    "type": "FeatureCollection",
    "features": [{
        "type": "Feature",
        "properties": {"name": "Selangor"},
        "geometry": {"type": "Polygon", "coordinates": [[
            [101.0, 2.8], [101.9, 2.8], [101.9, 3.8], [101.0, 3.8], [101.0, 2.8]]]},
    }],
}


@pytest.mark.parametrize("path", ["/maps", "/Cmaps"])
def test_maps_without_geojson_show_missing_message(app, auth_client, path):
    resp = auth_client.get(path)
    assert resp.status_code == 200
    assert "Map data missing" in _text(resp)
    assert list(Path(app.static_folder).glob("*map*.html")) == []


@pytest.mark.parametrize("kind", ["states", "choropleth"])
def test_map_frame_without_geojson_is_404(auth_client, kind):
    assert auth_client.get(f"/map_frame/{kind}").status_code == 404


def test_map_frame_unknown_kind_is_404(auth_client):
    assert auth_client.get("/map_frame/nope").status_code == 404


def test_dashboard_map_card_without_geojson_shows_message(auth_client):
    body = _text(auth_client.get("/"))
    assert 'id="map-missing"' in body
    assert 'id="mapFrame"' not in body


@pytest.fixture
def tiny_geojson(app, tmp_path):
    pytest.importorskip("geopandas")
    path = tmp_path / "tiny.geojson"
    path.write_text(json.dumps(TINY_GEOJSON), encoding="utf-8")
    app.config["GEOJSON_PATH"] = str(path)
    return path


@pytest.mark.parametrize("path, kind", [("/maps", "states"), ("/Cmaps", "choropleth")])
def test_map_frame_pages_embed_generated_map(app, auth_client, tiny_geojson, monkeypatch, path, kind):
    monkeypatch.setattr(views, "_map_cache", {})
    resp = auth_client.get(path)
    body = _text(resp)
    assert resp.status_code == 200
    assert "Map data missing" not in body
    assert f'src="/map_frame/{kind}"' in body

    frame = auth_client.get(f"/map_frame/{kind}")
    assert frame.status_code == 200 and frame.mimetype == "text/html"
    assert "Selangor" in _text(frame) and "leaflet" in _text(frame).lower()
    # Maps are served from memory; nothing is written into the static folder any more.
    assert list(Path(app.static_folder).glob("*map*.html")) == []


def test_map_frame_is_cached_until_data_changes(app, auth_client, tiny_geojson, monkeypatch):
    monkeypatch.setattr(views, "_map_cache", {})
    builds = []
    real_build = views._build_states_map
    monkeypatch.setattr(views, "_build_states_map", lambda gdf: builds.append(1) or real_build(gdf))

    assert auth_client.get("/map_frame/states").status_code == 200
    assert auth_client.get("/map_frame/states").status_code == 200
    assert len(builds) == 1

    with app.app_context():
        db.session.add(models.JobDetail(job_title="New job", states="selangor"))
        db.session.commit()
    assert auth_client.get("/map_frame/states").status_code == 200
    assert len(builds) == 2


def test_dashboard_map_card_with_geojson_embeds_map_frames(auth_client, tiny_geojson):
    body = _text(auth_client.get("/"))
    assert 'id="mapFrame" src="/map_frame/states"' in body
    assert '"/map_frame/choropleth"' in body
    assert 'id="map-missing"' not in body


# --------------------------------------------------------------------------------------------------------------
# JSON helpers used by the dashboard search box
# --------------------------------------------------------------------------------------------------------------

PROG_LANGS = {
    "powershell", "c#", "bash", "typescript", "powerbi", "rust", "golang", "c++", "c", "python", "sql", "java",
    "javascript", "html", "css", "php", "xml", "jquery", "json", "vb", "reactjs", "abap", "ajax", "kotlin",
    "angularjs",
}


def _fixture_prog_lang_keywords(app):
    with app.app_context():
        found = set()
        for (kw,) in db.session.query(models.JobDetail.keyword):
            if kw:
                found.update(k for k in kw.split(", ") if k in PROG_LANGS)
        return found


def test_dropdown_returns_matching_programming_keywords(app, auth_client):
    langs = _fixture_prog_lang_keywords(app)
    assert "sql" in langs
    resp = auth_client.get("/dropdown?query=SQ")
    assert resp.status_code == 200
    assert sorted(resp.get_json()) == sorted(k for k in langs if "sq" in k)


def test_dropdown_without_query_returns_all_programming_keywords(app, auth_client):
    assert sorted(auth_client.get("/dropdown").get_json()) == sorted(_fixture_prog_lang_keywords(app))


def test_dropdown_no_match_is_empty(auth_client):
    assert auth_client.get("/dropdown?query=zzzz").get_json() == []


def test_search_returns_grouped_skills_containing_query(app, auth_client):
    with app.app_context():
        expected = [[k, c] for k, c in views.tableJobsFunc() if "sql" in k.lower()][:10]
    resp = auth_client.get("/search?query=sql")
    data = resp.get_json()
    assert resp.status_code == 200
    assert data == expected
    assert data and all("sql" in combo for combo, _ in data)
    counts = [c for _, c in data]
    assert counts == sorted(counts, reverse=True)


def test_search_is_capped_at_ten(app, auth_client):
    with app.app_context():
        assert len(views.tableJobsFunc()) > 10, "fixture must have more than 10 groups for the cap to matter"
    assert len(auth_client.get("/search?query=").get_json()) == 10


# --------------------------------------------------------------------------------------------------------------
# Chat
# --------------------------------------------------------------------------------------------------------------

class _FakeReply:
    def __init__(self, text):
        self.text = text


class _FakeModel:
    def __init__(self):
        self.histories = []
        self.messages = []

    def start_chat(self, history):
        self.histories.append(list(history))
        model = self

        class _Session:
            def send_message(self, message):
                model.messages.append(message)
                return _FakeReply(f"echo: {message}")

        return _Session()


@pytest.fixture
def fake_chat(monkeypatch):
    model = _FakeModel()
    monkeypatch.setattr(views, "get_chat_model", lambda: model)
    monkeypatch.setattr(views, "_chat_histories", {})
    return model


def test_chat_without_key_is_503(auth_client, monkeypatch):
    monkeypatch.setattr(views, "_chat_histories", {})
    resp = auth_client.post("/chat", json={"message": "hello"})
    assert resp.status_code == 503
    assert "not configured" in resp.get_json()["error"]
    assert views._chat_histories == {}


@pytest.mark.parametrize("payload", [{}, {"message": ""}, {"message": "   "}, {"message": 42}, None])
def test_chat_without_message_is_400(auth_client, payload):
    kwargs = {"json": payload} if payload is not None else {"data": "not json"}
    resp = auth_client.post("/chat", **kwargs)
    assert resp.status_code == 400
    assert resp.get_json() == {"error": "No message provided"}


def test_chat_rejects_overlong_message(auth_client, fake_chat):
    resp = auth_client.post("/chat", json={"message": "x" * (views.CHAT_MAX_MESSAGE_LENGTH + 1)})
    assert resp.status_code == 400
    assert "too long" in resp.get_json()["error"]
    assert fake_chat.messages == []


def test_chat_with_fake_model_returns_reply(auth_client, user_id, fake_chat):
    resp = auth_client.post("/chat", json={"message": "What is Python?"})
    assert resp.status_code == 200
    assert resp.get_json() == {"response": "echo: What is Python?"}
    assert fake_chat.messages == ["What is Python?"]
    assert views._chat_histories[user_id] == [
        {"role": "user", "parts": ["What is Python?"]},
        {"role": "model", "parts": ["echo: What is Python?"]},
    ]

    auth_client.post("/chat", json={"message": "And SQL?"})
    assert fake_chat.histories[1] == views._chat_histories[user_id][:2]


def test_chat_history_is_not_shared_between_users(app, auth_client, fake_chat):
    auth_client.post("/chat", json={"message": "secret from user one"})

    create_user(app, email="second@example.com")
    other = app.test_client()
    assert login(other, email="second@example.com", password=TEST_PASSWORD).status_code == 302
    assert other.post("/chat", json={"message": "hi"}).status_code == 200

    assert fake_chat.histories[-1] == []
    assert all("secret from user one" not in str(h) for h in fake_chat.histories[1:])


def test_chat_history_is_capped(auth_client, user_id, fake_chat):
    for i in range(views.CHAT_HISTORY_LIMIT):
        assert auth_client.post("/chat", json={"message": f"m{i}"}).status_code == 200
    history = views._chat_histories[user_id]
    assert len(history) == views.CHAT_HISTORY_LIMIT
    assert history[-2] == {"role": "user", "parts": [f"m{views.CHAT_HISTORY_LIMIT - 1}"]}
    assert {"role": "user", "parts": ["m0"]} not in history


def test_chat_model_error_is_502_and_history_unchanged(auth_client, user_id, monkeypatch):
    class _BrokenModel:
        def start_chat(self, history):
            class _S:
                def send_message(self, message):
                    raise RuntimeError("upstream timeout")
            return _S()

    monkeypatch.setattr(views, "get_chat_model", lambda: _BrokenModel())
    monkeypatch.setattr(views, "_chat_histories", {})
    resp = auth_client.post("/chat", json={"message": "hello"})
    assert resp.status_code == 502
    assert "upstream" not in resp.get_json()["error"]
    assert views._chat_histories == {}


def test_chat_widget_hidden_when_chat_disabled(auth_client):
    body = _text(auth_client.get("/profile"))
    assert 'class="chatbox"' not in body
    assert "url: '/chat'" not in body


def test_chat_widget_shown_when_enabled_and_renders_messages_as_text(auth_client, fake_chat):
    body = _text(auth_client.get("/profile"))
    assert 'class="chatbox"' in body
    assert ".text(text)" in body
    # Old widget injected user input / model output as HTML (XSS).
    assert "${userInput}" not in body and "${data.response}" not in body


def test_chat_widget_hidden_for_anonymous_users(client, fake_chat):
    assert 'class="chatbox"' not in _text(client.get("/login"))


# --------------------------------------------------------------------------------------------------------------
# Association / chart pages
# --------------------------------------------------------------------------------------------------------------

def test_associate_keyword_page_lists_rules(app, auth_client):
    resp = auth_client.get("/associateKeyword")
    body = _text(resp)
    assert resp.status_code == 200
    assert 'id="keywords-table"' in body
    assert "frozenset" not in body
    rows = re.findall(r"<tr>\s*<td>(.*?)</td>\s*<td>(.*?)</td>\s*<td>([\d.]+%)</td>\s*<td>([\d.]+%)</td>", body)
    with app.app_context():
        assert len(rows) == models.AssociationRules.query.count()
    supports = [float(r[3].rstrip("%")) for r in rows]
    assert supports == sorted(supports)


def test_associate_keyword_sorting_by_confidence_desc(auth_client):
    body = _text(auth_client.get("/associateKeyword?sort_by=confidence&sort_order=desc"))
    rows = re.findall(r"<td>([\d.]+)%</td>\s*<td>[\d.]+%</td>", body)
    confidences = [float(c) for c in rows]
    assert confidences and confidences == sorted(confidences, reverse=True)


_RULE_ROW = re.compile(r"<tr>\s*<td>(.*?)</td>\s*<td>(.*?)</td>\s*<td>([\d.]+%)</td>\s*<td>([\d.]+%)</td>")


@pytest.mark.parametrize("query, equivalent", [
    ("sort_by=__class__&sort_order=drop", ""),
    ("sort_by=id", ""),
    ("sort_by=lift&sort_order=desc", "sort_order=desc"),
    ("sort_by=confidence&sort_order=__class__", "sort_by=confidence"),
])
def test_associate_keyword_invalid_sort_falls_back(app, auth_client, query, equivalent):
    with app.app_context():
        rules = models.AssociationRules
        by_id = [r.id for r in rules.query.order_by(rules.id)]
        by_support = [r.id for r in rules.query.order_by(rules.support)]
    assert by_id != by_support, "fixture order must differ from support order for this test to mean anything"

    resp = auth_client.get(f"/associateKeyword?{query}")
    assert resp.status_code == 200
    rows = _RULE_ROW.findall(_text(resp))
    assert rows and rows == _RULE_ROW.findall(_text(auth_client.get(f"/associateKeyword?{equivalent}")))


def test_pages_do_not_persist_reformatted_association_rules(app, auth_client):
    # dashAssociationRules()/sortingFuncAK() rewrite ORM rows in place (frozenset stripped, "%" strings in Float
    # columns). That is only harmless while nothing commits in the same request.
    def snapshot():
        with app.app_context():
            return [(r.antecedents, r.consequents, r.confidence, r.support)
                    for r in models.AssociationRules.query.order_by(models.AssociationRules.id)]

    before = snapshot()
    assert before[0][0].startswith("frozenset(")
    for path in ("/", "/associateKeyword", "/associateKeyword?sort_by=confidence", "/recommendation_page"):
        assert auth_client.get(path).status_code in (200, 302)
    assert snapshot() == before


def test_keyword_visualize_lists_keywords_with_links(app, auth_client):
    with app.app_context():
        _, df = views.keyword_counts_all()
        top_keyword, top_count = df.iloc[0]["Keyword"], int(df.iloc[0]["Count"])
    resp = auth_client.get("/keywordVisualize")
    body = _text(resp)
    assert resp.status_code == 200
    assert 'id="keywordTable"' in body
    assert f'href="/keyword_details/{top_keyword}">{top_keyword}</a></td>\n              <td>{top_count}</td>' in body
    all_keywords = json.loads(re.search(r"var allKeywords = (\[.*?\]);", body).group(1))
    assert top_keyword in all_keywords


def test_chart_page_contains_chart_data(app, auth_client):
    with app.app_context():
        total, df = views.keyword_counts()
    resp = auth_client.get("/chart")
    body = _text(resp)
    assert resp.status_code == 200
    assert 'id="programmingSkillChart"' in body
    labels = json.loads(re.search(r"const labels = (\[.*?\]);", body).group(1))
    counts = json.loads(re.search(r"const countData = (\[.*?\]);", body).group(1))
    assert labels == list(df["Keyword"])
    assert sum(counts) == total


def test_set_skills_table_matches_grouped_skills(app, auth_client):
    with app.app_context():
        grouped = views.tableJobsFunc()
    body = _text(auth_client.get("/setSkills"))
    assert body.count("<tr>") >= len(grouped)
    assert f"<td>{html.escape(grouped[0][0])}</td>" in body


# --------------------------------------------------------------------------------------------------------------
# Front-end asset regressions found in a headless-browser run
#
# These are string-level checks on the HTML; they cannot see JavaScript runtime errors (an earlier version of
# these tests happily pinned an ES-module build that throws in the browser). A real browser run remains the
# authoritative check for front-end changes.
# --------------------------------------------------------------------------------------------------------------

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "website" / "templates"
# Chart.js must be loaded as the classic-script UMD build. Both the unversioned jsdelivr URL and cdnjs's
# Chart.js/4.4.1/chart.min.js serve ES-module builds: loaded with a plain <script> they throw
# "SyntaxError: Cannot use import statement outside a module" and leave `Chart` undefined.
CHARTJS_UMD = "https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.js"
FORBIDDEN_SCRIPT_REFS = (
    "Chart.js/4.4.1/chart.min.js",
    'cdn.jsdelivr.net/npm/chart.js"',
    'cdn.jsdelivr.net/npm/chartjs-plugin-datalabels"',
)
STANDALONE_PAGES = ["/login", "/sign-up", "/forgot_password"]
_SCRIPT_SRC = re.compile(r'<script\b[^>]*\bsrc="([^"]+)"', re.IGNORECASE)


def _chartjs_scripts(source):
    # Chart.js core only; chartjs-plugin-* does not contain "chart.js".
    return [src for src in _SCRIPT_SRC.findall(source) if "chart.js" in src.lower() or "chart.umd" in src.lower()]


@pytest.mark.parametrize("template", sorted(p.name for p in TEMPLATES_DIR.glob("*.html")))
def test_templates_only_reference_pinned_umd_chartjs(template):
    source = (TEMPLATES_DIR / template).read_text(encoding="utf-8")
    for ref in FORBIDDEN_SCRIPT_REFS:
        assert ref not in source
    assert all(src == CHARTJS_UMD for src in _chartjs_scripts(source))


def test_chartjs_is_loaded_from_base_template_only():
    owners = {p.name for p in TEMPLATES_DIR.glob("*.html") if _chartjs_scripts(p.read_text(encoding="utf-8"))}
    assert owners == {"base.html"}


@pytest.mark.parametrize("path", ["/", "/chart", "/setSkills", "/details", "/profile", "/associateKeyword"])
def test_rendered_pages_load_chartjs_once_as_pinned_umd(auth_client, path):
    body = _text(auth_client.get(path))
    for ref in FORBIDDEN_SCRIPT_REFS:
        assert ref not in body
    assert _chartjs_scripts(body) == [CHARTJS_UMD]
    assert '<link rel="icon" href="data:,"' in body


@pytest.mark.parametrize("path", STANDALONE_PAGES)
def test_standalone_pages_declare_favicon(client, path):
    assert '<link rel="icon" href="data:,"' in _text(client.get(path))


class _LocalAssetRefs(HTMLParser):
    """Collects <img src>, <script src> and <link href> values that point at this server."""

    def __init__(self):
        super().__init__()
        self.refs = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        value = attrs.get("href") if tag == "link" else attrs.get("src") if tag in ("img", "script") else None
        if not value or value.startswith(("http:", "https:", "//", "data:", "#", "mailto:", "javascript:")):
            return
        self.refs.append((tag, value))


JSON_ROUTES = {"/dropdown", "/search", "/show_details"}
ASSET_PAGES = sorted(set(ALL_GET_ROUTES) - JSON_ROUTES - set(REDIRECTS_WITH_DETAILS)) + [
    "/jobDetails/{job_id}", "/keyword_details/{keyword}"]
# Pages whose images were broken by relative paths; they must keep at least one local <img>.
PAGES_WITH_LOCAL_IMAGES = {"/", "/profile", "/jobDetails/{job_id}", "/details", "/updateDetails"}


def _get_asset(app, client, url):
    """GET a referenced asset. Generated files live in the per-test static dir; the shipped assets are served
    read-only from the repo's static folder."""
    resp = client.get(url)
    if resp.status_code == 404 and urlparse(url).path.startswith("/static/"):
        tmp_static = app.static_folder
        app.static_folder = str(REPO_STATIC)
        try:
            resp = client.get(url)
        finally:
            app.static_folder = tmp_static
    return resp


@pytest.mark.parametrize("page", ASSET_PAGES)
def test_local_assets_referenced_by_page_resolve(app, details_client, sample_job, page):
    # Catches relative-path bugs such as src="images/pic06.jpg" on /jobDetails/<id>, which the browser resolves
    # to /jobDetails/images/pic06.jpg (404).
    url = page.format(job_id=sample_job["id"], keyword=_single_antecedent_keyword(app))
    resp = details_client.get(url)
    assert resp.status_code == 200 and resp.mimetype == "text/html"

    parser = _LocalAssetRefs()
    parser.feed(_text(resp))
    if page in PAGES_WITH_LOCAL_IMAGES:
        assert any(tag == "img" for tag, _ in parser.refs), f"{page} should reference a local image"

    broken = []
    for tag, ref in parser.refs:
        target = urlparse(urljoin(f"http://localhost{url}", ref))
        asset = _get_asset(app, details_client, target.path + (f"?{target.query}" if target.query else ""))
        if asset.status_code != 200:
            broken.append((tag, ref, target.path, asset.status_code))
        asset.close()
    assert not broken, f"{page}: broken local asset references {broken}"


def test_formhandler_js_guards_missing_dropdown():
    js = (REPO_STATIC / "assets" / "js" / "formhandler.js").read_text(encoding="utf-8")
    assert "document.getElementById('qualiDropdown').addEventListener" not in js
    assert re.search(r"if \(\s*qualiDropdown\s*\)\s*\{\s*qualiDropdown\.addEventListener\('change'", js)


@pytest.mark.parametrize("path, fixture", [("/details", "auth_client"), ("/updateDetails", "details_client")])
def test_quali_dropdown_still_present_where_formhandler_needs_it(request, path, fixture):
    body = _text(request.getfixturevalue(fixture).get(path))
    assert 'id="qualiDropdown"' in body and 'id="other-quali"' in body
    assert "assets/js/formhandler.js" in body


def test_create_network_graph_returns_consistent_data(app):
    with app.app_context():
        data = views.create_network_graph()
    fig = json.loads(data["graphJSON"])
    nodes = fig["data"][1]
    assert data["cmax"] == max(data["node_color"])
    assert len(nodes["text"]) == len(data["node_color"])
    edge_nodes = {n for e in data["edges"] for n in e}
    assert edge_nodes == set(nodes["text"])


# --------------------------------------------------------------------------------------------------------------
# Pre-release audit fixes (v1.0.0)
# --------------------------------------------------------------------------------------------------------------

DATA_PAGES = ["/", "/chart", "/keywordVisualize", "/associateKeyword", "/setSkills", "/details",
              "/recommendation_page", "/keyword_details/python", "/dropdown?query=a", "/search?query=a"]


@pytest.fixture
def empty_auth_client(empty_app):
    create_user(empty_app)
    client = empty_app.test_client()
    assert login(client).status_code == 302
    return client


@pytest.mark.parametrize("path", DATA_PAGES)
def test_pages_without_job_data_explain_how_to_load_it(empty_auth_client, path):
    # Schema exists (flask db upgrade) but `flask seed` has not run: no 500s, a clear instruction instead.
    resp = empty_auth_client.get(path)
    assert resp.status_code == 503
    assert "No job data loaded yet" in _text(resp)
    assert "uv run flask --app website seed" in _text(resp)


@pytest.mark.parametrize("path", ["/profile", "/show_details"])
def test_account_pages_work_without_job_data(empty_auth_client, path):
    assert empty_auth_client.get(path).status_code == 200


def test_anonymous_user_on_empty_database_still_goes_to_login(empty_app):
    resp = empty_app.test_client().get("/")
    assert resp.status_code == 302 and _location_path(resp) == "/login"


@pytest.mark.parametrize("form, message", [
    ({"email": "", "firstName": "Test"}, "valid email"),
    ({"email": "not-an-email", "firstName": "Test"}, "valid email"),
    ({"email": "user@example.com", "firstName": "T"}, "First name"),
])
def test_update_profile_rejects_invalid_values(app, auth_client, user_id, form, message):
    data = dict({"lastName": "User", "phoneNum": "1", "address": "a"}, **form)
    resp = auth_client.post("/update_profile", data=data)
    assert resp.status_code == 302 and _location_path(resp) == "/profile"
    assert message in _text(auth_client.get("/profile"))
    user = _user(app, user_id)
    assert (user.email, user.firstName) == ("user@example.com", "Test")


def test_dashboard_wordcloud_is_generated_once_and_reused(app, auth_client, monkeypatch):
    monkeypatch.setattr(views, "_wordcloud_signature", None)
    generated = []
    real_wordcloud = views.WordCloud

    class CountingWordCloud(real_wordcloud):
        def generate(self, text):
            generated.append(1)
            return super().generate(text)

    monkeypatch.setattr(views, "WordCloud", CountingWordCloud)
    assert auth_client.get("/").status_code == 200
    assert auth_client.get("/").status_code == 200
    assert len(generated) == 1
    assert (Path(app.static_folder) / "wordcloud.png").stat().st_size > 0
    assert not list(Path(app.static_folder).glob(".wordcloud-*"))  # temp file was swapped in, not left behind

    with app.app_context():
        db.session.add(models.JobDetail(job_title="New job", job_details="kubernetes kubernetes"))
        db.session.commit()
    assert auth_client.get("/").status_code == 200
    assert len(generated) == 2


def test_dashboard_does_not_inline_plotly_js(auth_client):
    import plotly.offline
    body = _text(auth_client.get("/"))
    # pio.to_html used to inline the whole ~4.7 MB plotly.js bundle on every dashboard request.
    assert len(body) < 1_000_000
    scripts = [src for src in _SCRIPT_SRC.findall(body) if "cdn.plot.ly" in src]
    assert scripts == [f"https://cdn.plot.ly/plotly-{plotly.offline.get_plotlyjs_version()}.min.js"]


def test_dashboard_search_escapes_query_and_reset_does_not_reload_page(auth_client):
    body = _text(auth_client.get("/"))
    assert "/dropdown?query=${encodeURIComponent(query)}" in body
    assert "/search?query=${encodeURIComponent(query)}" in body
    assert "fetch('/')" not in body
    assert "row.innerHTML" not in body


def test_sign_up_page_does_not_log_form_data_to_console(client):
    body = _text(client.get("/sign-up"))
    assert "console.log(key, value)" not in body


def test_login_page_links_to_forgot_password(client):
    assert 'href="/forgot_password"' in _text(client.get("/login"))

# --------------------------------------------------------------------------------------------------------------
# Shipped state boundaries (DATA/malaysia-with-regions_.geojson, geoBoundaries / OpenStreetMap, ODbL)
# --------------------------------------------------------------------------------------------------------------

SHIPPED_GEOJSON = Path(__file__).resolve().parents[2] / "DATA" / "malaysia-with-regions_.geojson"


def test_shipped_geojson_has_one_feature_per_state_with_app_names():
    data = json.loads(SHIPPED_GEOJSON.read_text(encoding="utf-8"))
    names = [f["properties"]["name"] for f in data["features"]]
    assert len(names) == len(set(names)) == 16
    # Every state name the job data can produce must exist on the map, otherwise its jobs are not drawn.
    app_names = {views.STATE_NAME_MAPPING.get(k, k) for k in views.STATE_NAME_MAPPING}
    assert app_names <= set(names)
    assert "OpenStreetMap" in data["attribution"]


def test_shipped_geojson_places_every_fixture_job_on_the_map(app, monkeypatch):
    pytest.importorskip("geopandas")
    app.config["GEOJSON_PATH"] = str(SHIPPED_GEOJSON)
    with app.app_context():
        states_df, merged = views._jobs_by_state(views.load_geojson())
    assert int(merged["count"].fillna(0).sum()) == int(states_df["count"].sum()) > 0


@pytest.mark.parametrize("path", ["/maps", "/Cmaps"])
def test_map_pages_credit_openstreetmap(app, auth_client, tiny_geojson, path):
    body = _text(auth_client.get(path))
    assert "OpenStreetMap contributors" in body and "openstreetmap.org/copyright" in body


def test_dashboard_map_credits_openstreetmap(auth_client, tiny_geojson):
    assert "OpenStreetMap contributors" in _text(auth_client.get("/"))