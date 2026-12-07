# Test-suite review

Fresh-eyes review of `WebApp/tests/`, done before the security-hardening and LLM-swap jobs.
Baseline: 346 passed, 11 xfailed. After the fixes: see the end of this file.

How the claims were checked (all scratch code lived in `%TEMP%\opencode`, nothing was committed):

- **File/network leaks:** a throwaway pytest plugin installed a `sys.addaudithook` and logged every file
  opened for writing, every `mkdir`/`remove`/`rename`, every `sqlite3.connect`, every socket connect and
  every subprocess outside the temp dir for a full run. Nothing was logged outside `%TEMP%`. There was no
  socket activity and no NLTK download. (`website/static/wordcloud.png` and `instance/techverse.db` did
  change during the run, but the cause was a dev server running at the same time (`main.py` plus
  `scripts/live_check.py`), not the tests.)
  The final run with coverage logged only these writes outside `%TEMP%`: Python `__pycache__`, the
  gitignored `.coverage` from pytest-cov, and `mkdir` of the existing matplotlib config directory in the
  user profile. None of them are in the repo source tree.
- **xfails:** ran with `--runxfail` and read every traceback. All 11 original xfails fail for the
  documented reason: BuildError for `url_for('login')`, AttributeError on `None`/`verification_code`,
  AttributeError on `AnonymousUserMixin.id` for the missing `@login_required`, the printed password, the
  4-digit code, and the shared chat history.
- **Smoke net:** in a scratch test, replaced `app.view_functions['views.element']` (a) with a function that
  raises and (b) with one that returns `("err", 500)`. Both were caught: `TESTING=True` propagates the
  exception, and the status assertion catches the returned 500.
- **Order dependence:** ran the whole suite in reverse node-id order. It was green.
- **Mutation checks for new tests:** in a scratch test, put the relative `images/pic06.jpg` back into
  `jobDetails.html` and the cdnjs `Chart.js/4.4.1/chart.min.js` back into `base.html` through a Jinja
  `DictLoader` override. The new tests failed on both.

## Findings

1. **HIGH**: `test_views.py::test_templates_do_not_load_unpinned_chartjs`,
   `::test_rendered_pages_load_chartjs_once_and_pinned`
   **Problem:** These tests encoded a wrong fix. They required `Chart.js/4.4.1/chart.min.js` from cdnjs,
   which is the ES-module build. In a real (headless Edge) browser it throws `SyntaxError: Cannot use
   import statement outside a module` and leaves `Chart` undefined, so the `/chart` and dashboard bar
   charts broke. The tests still passed because they only compare HTML strings. The app was fixed
   separately: `base.html` now loads `https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.js`.
   **Status: fixed.** The tests are now
   `test_templates_only_reference_pinned_umd_chartjs`, `test_chartjs_is_loaded_from_base_template_only`
   and `test_rendered_pages_load_chartjs_once_as_pinned_umd`. They require exactly one Chart.js `<script>`
   per page, which must be the pinned UMD URL. They forbid `Chart.js/4.4.1/chart.min.js` and the unpinned
   `cdn.jsdelivr.net/npm/chart.js"` in every template. The misleading comment is corrected.
   **General lesson:** string-level template tests cannot see JavaScript runtime failures. For any
   front-end change (CDN URLs, script order, inline JS), a real browser run is the authoritative check.
   These tests only stop a known-bad URL from coming back.

2. **HIGH**: `test_auth.py::test_forgot_password_known_email_sends_mail_via_fake_smtp`
   **Problem:** The test passed only because of the mock. `FakeSMTP.login(*args, **kwargs)` accepted the
   app's call `server.login(from_email)`, but the real `smtplib.SMTP.login(user, password)` needs a
   password. In production, `send_email` raises TypeError, swallows it and returns the error string. The
   verification mail is never sent, yet the test asserted a full `starttls/login/sendmail/quit` exchange
   (**app bug**).
   **Status: fixed.** `FakeSMTP` now mirrors the real method signatures, enforced by
   `test_fake_smtp_matches_real_signatures`. The old test is split into
   `test_forgot_password_known_email_redirects_and_contacts_smtp` (current behaviour) and
   `test_send_email_builds_message_when_smtp_accepts_it` (message content). A new strict xfail,
   `test_known_issue_forgot_password_actually_sends_mail`, records the bug. `FakeSMTP.instances` is now
   reset through monkeypatch, so the `ExplodingSMTP` test no longer leaks instances into the class
   attribute.

3. **MED**: every `xfail(strict=True)` in `test_auth.py` and `test_views.py`
   **Problem:** No `raises=` was set, so any exception counted as the expected failure. Examples: a
   NameError introduced in the test, or a half-done Job 2 fix that crashes in a new way.
   **Status: fixed.** Each marker now pins the observed failure: `AttributeError`, `BuildError`,
   `(AttributeError, BuildError)` or `AssertionError`. A different failure is now reported as a real
   failure.

4. **MED**: `test_views.py` route smoke net
   **Problem:** Only parameterless GET routes were auto-discovered. A new parameterised route
   (`/foo/<id>`) or POST endpoint would get no coverage and nothing would flag it. The POST branches of
   `/mencuba`, `/profile` and `/show_details` were never exercised.
   **Status: fixed.** `test_every_route_is_covered_by_smoke_net_or_dedicated_test` fails when any
   (rule, method) pair is neither in the smoke net nor listed in `ROUTES_COVERED_BY_DEDICATED_TESTS`. It
   also fails on stale entries. `test_logged_in_post_smoke` covers the three POST-as-GET endpoints.

5. **MED**: `conftest.py` environment scrub
   **Problem:** `os.environ` was cleaned before `import website`, but `website/config.py` calls
   `load_dotenv(WebApp/.env)` during that import. A developer's `.env` (as `RUNNING.md` suggests) would
   re-inject `SECRET_KEY`, `DATABASE_URL`, `DATA_DIR` and API keys for the whole session. After the
   Anthropic swap, an `ANTHROPIC_API_KEY` there would be live during the tests, which means possible real
   API calls.
   **Status: fixed.** `load_dotenv` is stubbed for that import. `ANTHROPIC_API_KEY` is scrubbed too, and
   the autouse fixture removes it per test. New tests: `test_setup_sanity.py::test_developer_environment_is_kept_out`
   and `test_config_and_filters.py::test_config_reads_only_webapp_dotenv`, which checks the real
   `load_dotenv` call is still made.

6. **MED**: `test_views.py::test_associate_keyword_invalid_sort_falls_back`
   **Problem:** It asserted only status 200. If the `sort_by`/`sort_order` whitelist were removed,
   `?sort_by=id` would still return 200.
   **Status: fixed.** The test is parametrised over hostile and non-whitelisted values. It checks that the
   rows equal those of the equivalent default ordering, and that the fixture's id order differs from its
   support order.

7. **MED**: missing negative case: data isolation between accounts
   **Problem:** No test showed that one user cannot see or modify another user's preferences or profile.
   That baseline matters before hardening.
   **Status: fixed.** Added `test_views.py::test_user_data_is_isolated_between_accounts` (`/show_details`,
   `/profile`, `/details`, `/updateDetails`, `/update_profile`).

8. **MED**: `test_views.py::test_details_get_lists_fixture_options`
   **Problem:** Over-broad `in` checks. The sample keyword `networks` occurs 4 times on `/details`, and
   role/category strings can match elsewhere on the page.
   **Status: fixed.** The test now matches the exact `<option value="X">X</option>` and adds a negative
   control.

9. **MED**: no test fetched locally referenced assets
   **Problem:** Relative `images/pic0X.jpg` in `jobDetails.html`/`left-sidebar.html` resolved to
   `/jobDetails/images/...` (404). Nothing caught it. The app was fixed separately with `url_for('static', ...)`.
   **Status: fixed.** `test_local_assets_referenced_by_page_resolve` renders every HTML GET page plus
   `/jobDetails/<id>` and `/keyword_details/<kw>`. It resolves every local `<img src>`, `<script src>` and
   `<link href>` against the page URL and requires `client.get` to return 200. Generated files come from
   the per-test static dir. Shipped assets are served read-only from the repo static folder. Pages that
   had the bug must keep at least one local `<img>`.

10. **LOW**: `test_auth.py::test_update_profile_pic_rejects_bad_uploads`
    **Problem:** It asserted only 302. The redirect target is `request.url`, which is the POST-only
    `/update_profilePic`, so the user ends up on **405 Method Not Allowed** (**app bug**).
    **Status: fixed.** Added strict xfail `test_known_issue_rejected_profile_pic_redirect_is_usable`.

11. **LOW**: `test_views.py::test_dashboard_with_details_user`, `test_setup_sanity.py::test_dashboard_renders_for_logged_in_user`,
    and the duplicate `/chat` 400/503 tests in `test_views.py` and `test_config_and_filters.py`
    **Problem:** Status-only duplicates of the smoke net. Each dashboard render costs about 0.6 s.
    **Status: fixed** for `test_dashboard_with_details_user` (identical to `test_logged_in_smoke_with_details[/]`,
    removed). **Won't fix** for the rest: the sanity file is meant as a quick self-check, and the chat
    duplicates take milliseconds and use different clients (anonymous and logged in).

12. **LOW**: `test_auth.py::test_sign_up_page_renders`
    **Problem:** Status-only.
    **Status: fixed.** It now asserts the form fields.

13. **LOW**: `test_views.py::test_search_is_capped_at_ten`
    **Problem:** `<= 10` would also pass for a fixture with fewer than 10 groups.
    **Status: fixed.** It asserts the fixture has more than 10 groups (it has 17) and the result is
    exactly 10.

14. **LOW**: `test_views.py::test_update_profile_duplicate_email_is_rolled_back`
    **Problem:** It did not prove the rollback branch ran.
    **Status: fixed.** It now asserts the `Error updating profile.` flash.

15. **LOW**: `test_recommendation.py::test_recommendation_page_with_null_skills_does_not_crash`
    **Problem:** Status-only.
    **Status: fixed.** It now asserts a ranked job card is rendered.

16. **LOW**: views mutate ORM rows in place (`dashAssociationRules`, `sortingFuncAK`, `sortingFuncAKPL`)
    **Problem:** These functions strip `frozenset(...)` and write `"78.68%"` strings into Float columns on
    session-attached objects. On `/` the autoflush in `create_network_graph()` even flushes them inside
    the transaction. This is only harmless because nothing commits in the same request (latent **app
    bug**). It would corrupt data if, say, chat history were persisted in the same request later.
    **Status: fixed** (regression guard). Added `test_pages_do_not_persist_reformatted_association_rules`.

17. **LOW**: `test_models_populate.py::test_default_data_paths_point_to_existing_repo_data_files`
    **Problem:** It depends on the real `DATA/*.csv`, so it is not hermetic.
    **Status: won't fix.** The files are whitelisted in `.gitignore`/tracked, and checking that the repo
    ships them is the purpose of the test.

18. **LOW**: `test_config_and_filters.py::test_config_module_is_restored_after_reload_tests`
    **Problem:** It is only meaningful when it runs after the reload tests (file order).
    **Status: won't fix.** It still holds in any order (monkeypatch restores the module), and the reversed
    run was green.

19. **LOW**: `conftest.py::_isolate`
    **Problem:** It patches `_stopwords_cache`, so the real NLTK corpus lookup never runs in the suite.
    **Status: won't fix.** That is intentional to avoid network downloads, and the lookup/download logic
    is covered with fakes in `test_config_and_filters.py`.

20. **LOW**: front end, `home.html`/`networkGraph.html`/`treemap.html`
    **Problem:** They load `cdn.plot.ly/plotly-latest.min.js` (frozen at plotly.js 1.58.5), while
    `pio.to_html(..., include_plotlyjs=True)` also inlines the Python package's plotly.js. Two plotly.js
    versions end up on the dashboard. `home.html` also loads a second jQuery (3.5.1 slim) after
    `base.html`'s 3.4.1.
    **Status: won't fix.** This is front-end app code, and only a browser run can tell whether it actually
    breaks anything. It is flagged for the headless-Edge check.

Not a problem: randomness (unseeded `spring_layout`, WordCloud) is only checked structurally;
`views.history`, `_chat_model` and `_stopwords_cache` are always reset through monkeypatch; and tests that
expect ties compare sets.

## Counts

- HIGH: 2 (both fixed)
- MED: 7 (all fixed)
- LOW: 11 (6 fixed, 1 partly fixed, 4 won't fix)

## App bugs found (described, not fixed)

- **`auth.send_email` never sends mail** (item 2). It calls `SMTP.login(from_email)` without a password,
  swallows the TypeError, and `/forgot_password` ignores the returned error. The sender address is
  hard-coded and there is no credentials config.
- **Rejected profile-picture uploads redirect to a 405** (item 10). The redirect target is
  `redirect(request.url)` on a POST-only route.
- **Latent:** views rewrite association-rule ORM rows in place, putting string percentages into Float
  columns (item 16).
- **Suspected front-end issues:** two plotly.js versions and two jQuery versions on the dashboard
  (item 20).

## Final result

`.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider` gives **383 passed, 13 xfailed** in about 50 s (coverage is still 98%). The suite was also green in reverse node-id order.
