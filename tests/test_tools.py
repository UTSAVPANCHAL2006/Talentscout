"""The search tool's argument validation and its calls to the (fake) jobs API."""

from scout.tools.search_jobs import where_or_none, search_jobs


def test_country_names_mean_whole_country():
    # Adzuna returns 0 results for where="United Kingdom"; the whole country needs no `where`
    assert [where_or_none(x) for x in ("United Kingdom", "UK", "gb", "india", "Remote", "", None)] == [None] * 7
    assert where_or_none(" Austin, Texas ") == "Austin, Texas"
    assert where_or_none("Texas") == "Texas"  # a state is a real place to search


def test_tool_drops_country_name_before_calling_the_api(fake_adzuna):
    content, artifact = search_jobs.func(what="Software Engineer", country="gb", where="United Kingdom", pages=1)
    assert fake_adzuna.calls[0]["where"] is None
    assert artifact["postings"] and "error" not in content.lower().replace('"error": null', "")


def test_paging_reports_where_to_continue(fake_adzuna):
    import json
    content, artifact = search_jobs.func(what="Data Analyst", country="in", where="Bangalore", pages=1)
    summary = json.loads(content)
    if summary["more_available"]:
        assert summary["next_start_page"] == 2
        _, more = search_jobs.func(what="Data Analyst", country="in", where="Bangalore", pages=1, start_page=2)
        assert fake_adzuna.calls[-1]["page"] == 2
    else:
        assert summary["next_start_page"] is None
