from django.urls import reverse


def test_public_openapi_documents_assignment_body_and_internal_credentials(client):
    response = client.get(
        reverse("schema"), HTTP_ACCEPT="application/vnd.oai.openapi+json"
    )
    assert response.status_code == 200
    schema = response.json()
    paths = schema["paths"]
    assignment = paths["/api/v1/consultations/{session_id}/assign/"]["post"]
    assert assignment["requestBody"]["content"]["application/json"]["schema"][
        "$ref"
    ].endswith("/AssignmentInput")
    callback = paths["/api/v1/internal/recharge-callback/"]["post"]
    billing = paths["/api/v1/internal/consultations/{session_id}/bill/"]["post"]
    assert callback["security"] == [{"rechargeKey": []}]
    assert billing["security"] == [{"billingKey": []}]
    assert client.get(reverse("swagger")).status_code == 200
