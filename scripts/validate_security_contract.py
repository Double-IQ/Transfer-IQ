#!/usr/bin/env python3
"""Static security invariants for the TransferIQ OpenAPI contract.

This checks that security decisions remain represented in the API document.
It does not test runtime enforcement; those tests are specified in
 tests/security/ACCEPTANCE-PLAN.md.
"""
from pathlib import Path
import sys

import yaml


ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = ROOT / "api" / "openapi.yaml"
PLAN_PATH = ROOT / "tests" / "security" / "ACCEPTANCE-PLAN.md"
EVENTS_PATH = ROOT / "api" / "EVENTS.md"


def fail(message: str) -> None:
    print(f"FAIL: {message}", file=sys.stderr)
    raise SystemExit(1)


def require(condition: bool, message: str) -> None:
    if not condition:
        fail(message)


def operation_is_secured(operation: dict, global_security: list) -> bool:
    return bool(operation.get("security", global_security))


def main() -> None:
    with SPEC_PATH.open("r", encoding="utf-8") as handle:
        spec = yaml.safe_load(handle)

    require(isinstance(spec, dict), "OpenAPI document did not parse as a mapping")
    paths = spec.get("paths", {})
    components = spec.get("components", {})
    schemas = components.get("schemas", {})
    schemes = components.get("securitySchemes", {})
    global_security = spec.get("security", [])

    # Every protected operation must describe the shared authentication and
    # authorization failures. Public first-run/login/health operations are
    # intentionally excluded by their explicit security: [] declaration.
    protected_count = 0
    for path, path_item in paths.items():
        for method in ("get", "post", "put", "patch", "delete"):
            operation = path_item.get(method)
            if not operation or not operation_is_secured(operation, global_security):
                continue
            protected_count += 1
            responses = operation.get("responses", {})
            require("401" in responses, f"{method.upper()} {path} is missing 401")
            require("403" in responses, f"{method.upper()} {path} is missing 403")
    require(protected_count >= 20, "Unexpectedly few protected API operations were checked")

    # All async job creators must point clients at the common polling resource.
    async_creators = ("testConnection", "createFileOperation", "createDiagnosticBundle")
    for operation_id in async_creators:
        found = [
            operation
            for path_item in paths.values()
            for method in ("get", "post", "put", "patch", "delete")
            if (operation := path_item.get(method)) and operation.get("operationId") == operation_id
        ]
        require(len(found) == 1, f"Expected exactly one operationId {operation_id}")
        response = found[0].get("responses", {}).get("202")
        require(response is not None, f"{operation_id} must return 202")
        location = response.get("headers", {}).get("Location", {})
        require(location.get("required") is True, f"{operation_id} must require Location")
        require(location.get("schema", {}).get("format") == "uri-reference",
                f"{operation_id} Location must be a URI reference")

    require("/operations/{operation_id}" in paths, "Common operation polling route is missing")
    require(paths["/operations/{operation_id}"].get("get", {}).get("operationId") == "getOperation",
            "Common operation polling route has the wrong operationId")

    # Session cookie must remain host-only and protected from script access.
    session_scheme = schemes.get("sessionCookie", {})
    require(session_scheme.get("name") == "__Host-tq_session",
            "Session cookie name must retain the __Host- prefix")
    cookie_header = components.get("headers", {}).get("SessionCookie", {})
    cookie_description = cookie_header.get("description", "")
    require(cookie_header.get("required") is True, "Set-Cookie must be a required response header")
    for attribute in ("HttpOnly", "Secure", "SameSite=Strict", "Path=/", "no",
                      "Domain", "idle", "absolute"):
        require(attribute.lower() in cookie_description.lower(),
                f"Session cookie profile is missing {attribute}")

    # Local filesystem access must not regress to a second cookie or arbitrary
    # browser-supplied paths.
    require("localAdminSession" not in schemes, "Legacy localAdminSession scheme must stay removed")
    require("/files/roots/selection" in paths, "Native directory-picker route is missing")
    root_create = paths.get("/files/roots", {}).get("post", {})
    root_request_ref = (
        root_create.get("requestBody", {})
        .get("content", {})
        .get("application/json", {})
        .get("schema", {})
        .get("$ref", "")
    )
    require(root_request_ref.endswith("/RootCreateRequest"),
            "Root registration must use RootCreateRequest")
    require("selection_handle" in schemas.get("RootCreateRequest", {}).get("properties", {}),
            "RootCreateRequest must require the native picker handle")

    # Credential payloads must be discriminated and distinct.
    profile_properties = schemas.get("ConnectionCreateRequest", {}).get("properties", {})
    require("authentication" not in profile_properties and "secret" not in profile_properties,
            "ConnectionCreateRequest must not accept secret material")
    credential_union = schemas.get("CredentialReplaceRequest", {}).get("oneOf", [])
    credential_refs = {item.get("$ref", "").rsplit("/", 1)[-1] for item in credential_union}
    require({"PasswordCredential", "PrivateKeyCredential"}.issubset(credential_refs),
            "CredentialReplaceRequest must discriminate password and private-key credentials")
    private_key = schemas.get("PrivateKeyCredential", {}).get("properties", {})
    require("private_key_pem" in private_key and "passphrase" in private_key,
            "Private-key material and passphrase must remain separate")

    # Outbound connection policy must explicitly cover DNS answers and FTP data
    # endpoints in the engine, not merely validate the hostname's syntax.
    connection_create = next(
        op for item in paths.values() for method in ("get", "post", "put", "patch", "delete")
        if (op := item.get(method)) and op.get("operationId") == "createConnection"
    )
    connection_test = next(
        op for item in paths.values() for method in ("get", "post", "put", "patch", "delete")
        if (op := item.get(method)) and op.get("operationId") == "testConnection"
    )
    egress_text = (connection_create.get("description", "") + " " +
                   connection_test.get("description", "")).lower()
    for term in ("a and aaaa", "reconnect", "ftp/ftps passive", "policy"):
        require(term in egress_text, f"Outbound policy contract is missing {term}")

    # Idempotency and concurrency rules must remain normative.
    idem_description = schemes.get("idempotencyKey", {}).get("description", "").lower()
    for term in ("128 bits", "24 hours", "in-flight", "replays", "409 idempotency_key_reused"):
        require(term in idem_description, f"Idempotency contract is missing {term}")
    if_match = components.get("parameters", {}).get("IfMatch", {})
    require("strong etag" in if_match.get("description", "").lower(),
            "If-Match must describe strong ETag semantics")
    require("PreconditionRequired" in components.get("responses", {}),
            "428 precondition response component is missing")
    transfer_command = schemas.get("TransferCommandRequest", {}).get("description", "").lower()
    require("409 transfer_state_version_conflict" in transfer_command,
            "Transfer state-version conflict must remain distinct from HTTP ETag conflicts")

    # WebSocket protocol and replay semantics must be specified outside the
    # HTTP handshake summary and linked from the OpenAPI operation.
    events_operation = paths.get("/events", {}).get("get", {})
    require(events_operation.get("x-transferiq-protocol") == "websocket",
            "Events endpoint must be explicitly identified as WebSocket")
    require(events_operation.get("x-transferiq-event-contract") == "api/EVENTS.md",
            "Events endpoint must link to api/EVENTS.md")
    subprotocol = next(
        (parameter for parameter in events_operation.get("parameters", [])
         if parameter.get("name") == "Sec-WebSocket-Protocol"),
        None,
    )
    require(subprotocol is not None and
            subprotocol.get("schema", {}).get("const") == "transferiq.v1",
            "WebSocket handshake must require transferiq.v1")
    upgrade = events_operation.get("responses", {}).get("101", {})
    require(upgrade.get("headers", {}).get("Sec-WebSocket-Protocol", {})
            .get("schema", {}).get("const") == "transferiq.v1",
            "WebSocket 101 response must confirm transferiq.v1")

    # The runtime test plan is part of the contract's security traceability.
    require(EVENTS_PATH.exists(), "WebSocket event contract is missing")
    events_contract = EVENTS_PATH.read_text(encoding="utf-8")
    for event_term in ("snapshot barrier", "replay", "backpressure", "hmac", "stream_sequence", "EVT-01", "EVT-12"):
        require(event_term.lower() in events_contract.lower(),
                f"WebSocket event contract is missing {event_term}")
    require(PLAN_PATH.exists(), "Security acceptance-test plan is missing")
    plan = PLAN_PATH.read_text(encoding="utf-8")
    for test_id in ("AUTH-01", "AUTH-13", "FS-01", "FS-08", "CRED-01",
                    "CRED-07", "NET-01", "NET-10", "API-01", "API-10"):
        require(test_id in plan, f"Security acceptance plan is missing {test_id}")

    print(f"PASS: {protected_count} protected operations include 401/403.")
    print(f"PASS: {len(async_creators)} asynchronous creators use the common operation resource.")
    print("PASS: cookie, local filesystem, credential, outbound-network, idempotency,")
    print("      concurrency and security-test-plan invariants are present.")
    print("NOTE: These are static contract checks, not runtime security tests.")


if __name__ == "__main__":
    main()
