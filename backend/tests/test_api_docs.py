def test_openapi_documents_every_api_route(client):
    response = client.get("/openapi.json")

    assert response.status_code == 200
    schema = response.json()
    assert schema["info"] == {
        "title": "LowestPriceSweden API",
        "version": "v1",
        "description": "API for comparing product prices across Swedish retailers.",
    }

    expected_methods = {
        "/api/v1/healthz": {"get"},
        "/api/v1/catalog/summary": {"get"},
        "/api/v1/products": {"get"},
        "/api/v1/products/{gtin}": {"get"},
        "/api/v1/carts": {"post"},
        "/api/v1/carts/{cart_id}": {"get"},
        "/api/v1/carts/{cart_id}/items": {"post"},
        "/api/v1/carts/{cart_id}/items/{item_id}": {"patch", "delete"},
        "/api/v1/orders": {"post"},
        "/api/v1/orders/{order_id}": {"get"},
        "/api/feedback": {"post"},
    }
    assert {
        path: {method for method in operations if method in {"get", "post", "patch", "delete"}}
        for path, operations in schema["paths"].items()
    } == expected_methods

    assert schema["paths"]["/api/v1/products"]["get"]["summary"]
    assert schema["paths"]["/api/v1/products"]["get"]["tags"] == ["Catalog"]
    assert schema["paths"]["/api/feedback"]["post"]["summary"] == "Submit website feedback"
    assert schema["paths"]["/api/feedback"]["post"]["tags"] == ["Feedback"]


def test_swagger_and_redoc_documentation_urls(client):
    for path in ("/docs", "/redoc", "/swagger"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/html")

    assert "/openapi.json" in client.get("/swagger").text


def test_swagger_json_alias_matches_openapi_document(client):
    openapi_response = client.get("/openapi.json")
    swagger_response = client.get("/swagger.json")

    assert swagger_response.status_code == 200
    assert swagger_response.headers["content-type"].startswith("application/json")
    assert swagger_response.json() == openapi_response.json()
