from fastapi.testclient import TestClient

from damnit_api.main import create_app


def test_an_answer_comes_back_gzipped_to_a_client_that_accepts_it():
    client = TestClient(create_app())

    response = client.get("/openapi.json", headers={"Accept-Encoding": "gzip"})

    assert response.status_code == 200
    assert response.headers["content-encoding"] == "gzip"
    assert response.json()["openapi"]
