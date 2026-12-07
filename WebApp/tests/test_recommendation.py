"""Tests for the TF-IDF / cosine-similarity job recommender and the pure helpers in website/views.py."""
from collections import Counter

import pandas as pd
import pytest

from conftest import create_user, login
from website import db, models, views

# Controlled job set: everything is in Selangor / Full time, so the location and employment-type bonuses are
# identical and the ranking is decided purely by text similarity.
CONTROLLED_JOBS = [
    dict(job_title="Python Data Engineer", keyword="python, sql, spark", role="data-engineer",
         subclass_description="Engineering - Software"),
    dict(job_title="Python Web Developer", keyword="python, django", role="web-developer",
         subclass_description="Web Development & Production"),
    dict(job_title="Payroll Accountant", keyword="payroll, excel", role="accountant",
         subclass_description="Accounting"),
    dict(job_title="Warehouse Supervisor", keyword="forklift, logistics", role="supervisor",
         subclass_description="Warehousing"),
]

SQL_PYTHON_PREFS = {
    "skills": "python, sql",
    "location": "selangor",
    "Employment_Type": "full time",
    "role": "",
    "subclass_description": "",
}


def _add_jobs(app, jobs, states="selangor", employment_type="Full time"):
    with app.app_context():
        ids = []
        for job in jobs:
            row = models.JobDetail(states=states, employment_type=employment_type, company_name="ACME",
                                   teaser="teaser", **job)
            db.session.add(row)
            db.session.flush()
            ids.append(row.id)
        db.session.commit()
        return ids


def _recommend(app, prefs):
    with app.test_request_context():
        return views.filter_and_recommend(dict(prefs))


@pytest.fixture
def controlled_app(empty_app):
    _add_jobs(empty_app, CONTROLLED_JOBS)
    return empty_app


def _logged_in_client(app, details=None):
    user_id = create_user(app)
    client = app.test_client()
    assert login(client).status_code == 302
    if details is not None:
        with app.app_context():
            db.session.add(models.userDetails(user_id=user_id, **details))
            db.session.commit()
    return client


# --------------------------------------------------------------------------------------------------------------
# filter_and_recommend
# --------------------------------------------------------------------------------------------------------------

def test_recommender_ranks_matching_skills_first(controlled_app):
    result = _recommend(controlled_app, SQL_PYTHON_PREFS)

    assert isinstance(result, pd.DataFrame)
    titles = list(result["job_title"])
    assert titles[0] == "Python Data Engineer"
    assert titles[1] == "Python Web Developer"
    assert set(titles[2:]) == {"Payroll Accountant", "Warehouse Supervisor"}

    scores = dict(zip(result["job_title"], result["similarity_score"]))
    assert scores["Python Data Engineer"] > scores["Python Web Developer"] > 0
    assert scores["Payroll Accountant"] < scores["Python Web Developer"]


def test_recommender_scores_sorted_descending_and_bounded(controlled_app):
    result = _recommend(controlled_app, SQL_PYTHON_PREFS)
    match = list(result["match_score"])
    assert match == sorted(match, reverse=True)
    sims = list(result["similarity_score"])
    assert sims == sorted(sims, reverse=True)
    assert all(0 <= s <= 100 for s in sims)
    # location (2) + employment type (1) bonuses are added on top of the raw cosine similarity
    assert all(m >= 3 for m in match)


def test_recommender_returns_at_most_five(empty_app):
    _add_jobs(empty_app, [dict(job_title=f"Python Dev {i}", keyword="python", role="developer",
                               subclass_description="Developers/Programmers") for i in range(8)])
    result = _recommend(empty_app, SQL_PYTHON_PREFS)
    assert len(result) == 5


def test_recommender_role_filter_and_bonus(controlled_app):
    prefs = dict(SQL_PYTHON_PREFS, role="web-developer, accountant")
    result = _recommend(controlled_app, prefs)
    assert set(result["job_title"]) == {"Python Web Developer", "Payroll Accountant"}
    # both get the role bonus; the python job wins on similarity
    assert list(result["job_title"])[0] == "Python Web Developer"


def test_recommender_filters_on_location_and_employment_type(empty_app):
    _add_jobs(empty_app, CONTROLLED_JOBS[:1])
    _add_jobs(empty_app, [dict(CONTROLLED_JOBS[0], job_title="Penang Python Engineer")], states="penang")
    _add_jobs(empty_app, [dict(CONTROLLED_JOBS[0], job_title="Contract Python Engineer")],
              employment_type="Contract/Temp")
    result = _recommend(empty_app, SQL_PYTHON_PREFS)
    assert list(result["job_title"]) == ["Python Data Engineer"]


def test_recommender_drops_duplicate_postings(empty_app):
    _add_jobs(empty_app, [CONTROLLED_JOBS[0], CONTROLLED_JOBS[0], CONTROLLED_JOBS[2]])
    result = _recommend(empty_app, SQL_PYTHON_PREFS)
    assert Counter(result["job_title"])["Python Data Engineer"] == 1


def test_recommender_no_matching_jobs_returns_empty(controlled_app):
    result = _recommend(controlled_app, dict(SQL_PYTHON_PREFS, location="sabah"))
    assert isinstance(result, pd.DataFrame)
    assert result.empty


def test_recommender_on_empty_database_returns_empty(empty_app):
    assert _recommend(empty_app, SQL_PYTHON_PREFS).empty


def test_recommender_on_fixture_data_prefers_sample_job(app, sample_job):
    prefs = {
        "skills": sample_job["keyword"].lower(),
        "location": sample_job["states"].lower(),
        "Employment_Type": sample_job["employment_type"].lower(),
        "role": sample_job["role"].lower(),
        "subclass_description": sample_job["subclass_description"].lower(),
    }
    result = _recommend(app, prefs)
    assert not result.empty
    assert result.iloc[0]["id"] == sample_job["id"]
    assert (result["states"].str.lower() == sample_job["states"].lower()).all()


# --------------------------------------------------------------------------------------------------------------
# /recommendation_page
# --------------------------------------------------------------------------------------------------------------

def _details(**overrides):
    base = dict(skills="python, sql", location="selangor", employmentType="Full time", role="",
                category="", fieldOfStudy="CS", qualification="degree", yearsOfExp=1)
    base.update(overrides)
    return base


def test_recommendation_page_lists_ranked_jobs(controlled_app):
    client = _logged_in_client(controlled_app, _details())
    resp = client.get("/recommendation_page")
    body = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert "#1 - Python Data Engineer" in body
    assert "#2 - Python Web Developer" in body
    assert body.index("#1 - Python Data Engineer") < body.index("#2 - Python Web Developer")


def test_recommendation_page_no_matching_jobs_renders_message(controlled_app):
    client = _logged_in_client(controlled_app, _details(location="sabah"))
    resp = client.get("/recommendation_page")
    body = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert "No jobs match your preferences yet. Try a different location, role or employment type." in body
    assert "card-title" not in body


def test_recommendation_page_with_null_skills_does_not_crash(controlled_app):
    client = _logged_in_client(controlled_app, _details(skills=None))
    resp = client.get("/recommendation_page")
    assert resp.status_code == 200
    assert "#1 - " in resp.get_data(as_text=True)


def test_recommendation_page_without_details_redirects(controlled_app):
    client = _logged_in_client(controlled_app)
    resp = client.get("/recommendation_page")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/details")


def test_recommendation_page_fixture_data_shows_skill_recommendations(app, details_client, user_id):
    with app.app_context():
        models.userDetails.query.filter_by(user_id=user_id).one().skills = "HTML"
        db.session.commit()
        expected = views.get_skill_recommendation("html")
    assert "css" in expected
    resp = details_client.get("/recommendation_page")
    body = resp.get_data(as_text=True)
    assert resp.status_code == 200
    for s in expected:
        assert f"<li>{s}</li>" in body


# --------------------------------------------------------------------------------------------------------------
# Skill recommendation from association rules
# --------------------------------------------------------------------------------------------------------------

def test_get_skill_recommendation_from_fixture_rules(app):
    with app.app_context():
        recs = views.get_skill_recommendation("html")
        rules = views.process_data_association(models.AssociationRules.query.all())

    expected_support = {}
    for r in rules:
        if r["antecedents"] <= {"html"}:
            for s in r["consequents"] - {"html"}:
                expected_support[s] = max(expected_support.get(s, 0), r["support"])
    expected = [s for s, _ in sorted(expected_support.items(), key=lambda kv: kv[1], reverse=True)[:5]]

    assert recs == expected
    assert "css" in recs
    assert "html" not in recs
    assert len(recs) <= 5


@pytest.mark.parametrize("skills", ["", "zzz-unknown"])
def test_get_skill_recommendation_no_rules_match(app, skills):
    with app.app_context():
        assert views.get_skill_recommendation(skills) == []


# --------------------------------------------------------------------------------------------------------------
# Pure helpers
# --------------------------------------------------------------------------------------------------------------

def test_format_keywords_maps_frequencies():
    result = views.format_keywords("frozenset({'html', 'css'})", {"html": 12})
    assert result == [{"keyword": "html", "freq": 12}, {"keyword": "css", "freq": 0}]


def test_format_keywords_single_keyword():
    assert views.format_keywords("frozenset({'sql'})", {"sql": 3}) == [{"keyword": "sql", "freq": 3}]


def test_process_keyword_formats_and_sorts_by_confidence():
    class Row:
        def __init__(self, ant, con, confidence, support):
            self.antecedents, self.consequents = ant, con
            self.confidence, self.support = confidence, support

    rows = [Row("frozenset({'html'})", "frozenset({'css'})", 0.5, 0.1),
            Row("frozenset({'html'})", "frozenset({'javascript', 'css'})", 0.9, 0.05)]
    result = views.process_keyword(rows, {"css": 4, "html": 7})
    assert [r["confidence"] for r in result] == ["90.00%", "50.00%"]
    assert result[0]["support"] == "5.00%"
    assert result[1]["formatted_consequents"] == [{"keyword": "css", "freq": 4}]
    assert result[0]["formatted_antecedents"] == [{"keyword": "html", "freq": 7}]


def test_sort_and_combine():
    assert views.sort_and_combine("sql, python", "java") == "java, python, sql"


def test_table_jobs_func_groups_sorted_combinations():
    data = [
        {"filtered_keywords": "sql, python"},
        {"filtered_keywords": "python, sql"},
        {"filtered_keywords": "java"},
        {"filtered_keywords": ""},
        {"filtered_keywords": "python, sql"},
        {"filtered_keywords": "java"},
        {"filtered_keywords": "c#"},
    ]
    assert views.tableJobsFunc(data) == [("python, sql", 3), ("java", 2), ("c#", 1)]


def test_table_jobs_func_empty_list():
    assert views.tableJobsFunc([]) == []


def test_table_jobs_func_requires_filtered_keywords():
    with pytest.raises(KeyError):
        views.tableJobsFunc([{"keyword": "python"}])


def _db_keyword_counter(app, only=None):
    with app.app_context():
        counter = Counter()
        for (kw,) in db.session.query(models.JobDetail.keyword):
            if kw:
                counter.update(k for k in kw.split(", ") if only is None or k in only)
        return counter


def test_keyword_counts_matches_database(app):
    with app.app_context():
        total, df = views.keyword_counts()
    expected = _db_keyword_counter(app, only={
        "powershell", "c#", "bash", "typescript", "powerbi", "rust", "golang", "c++", "c", "python", "sql",
        "java", "javascript", "html", "css", "php", "xml", "jquery", "json", "vb", "reactjs", "abap", "ajax",
        "kotlin", "angularjs"})
    assert dict(zip(df["Keyword"], df["Count"])) == dict(expected)
    assert total == sum(expected.values())
    assert list(df["Count"]) == sorted(df["Count"], reverse=True)


def test_keyword_counts_all_matches_database(app):
    with app.app_context():
        total, df = views.keyword_counts_all()
    expected = _db_keyword_counter(app)
    assert dict(zip(df["Keyword"], df["Count"])) == dict(expected)
    assert total == sum(expected.values())


def test_keyword_counts_with_explicit_dataframe():
    data = pd.DataFrame({"filtered_keywords": ["python, sql", "sql", None]})
    total, df = views.keyword_counts(data)
    assert total == 3
    assert list(df.itertuples(index=False, name=None)) == [("sql", 2), ("python", 1)]


def test_filter_data_keeps_only_jobs_with_programming_keywords(app):
    with app.app_context():
        records, df = views.filter_data()
        n_jobs = models.JobDetail.query.count()
    assert len(records) == len(df) < n_jobs
    assert all(r["filtered_keywords"] for r in records)
    for r in records:
        assert set(r["filtered_keywords"].split(", ")) <= set(r["keyword"].split(", "))


def test_frequent_itemsets_strip_frozenset(app):
    with app.app_context():
        df = views.frequentItemsets()
        n = models.FrequenItemsets.query.count()
    assert len(df) == n
    assert not df["itemsets"].str.contains("frozenset").any()
