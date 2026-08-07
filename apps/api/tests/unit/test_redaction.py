from tracedrill.observability.redaction import redact_value


def test_nested_secrets_are_redacted():
    payload = {
        "authorization": "Bearer super-secret",
        "nested": {"api_key": "abc123", "safe": "visible"},
        "message": "api_key=leaked-value",
    }
    redacted = redact_value(payload)
    encoded = str(redacted)
    assert "super-secret" not in encoded
    assert "abc123" not in encoded
    assert "leaked-value" not in encoded
    assert redacted["nested"]["safe"] == "visible"
