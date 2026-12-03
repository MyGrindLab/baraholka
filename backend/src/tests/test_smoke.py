"""Smoke tests: the real app starts, serves its schema and answers health checks.

They catch dependency upgrades (FastAPI, Pydantic, Starlette...) that break
the app as a whole.
"""


def test_openapi_schema_builds(client):
    res = client.get("/openapi.json")
    assert res.status_code == 200
    assert res.json()["paths"]


def test_health(client):
    assert client.get("/api/health").status_code == 200
