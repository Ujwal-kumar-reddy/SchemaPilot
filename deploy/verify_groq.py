"""Opt-in live verification against an isolated local SchemaPilot instance."""
import argparse
import secrets
from urllib.parse import urlsplit
from uuid import uuid4

import httpx


def checked(response, status, stage):
    if response.status_code != status:
        raise RuntimeError(f"{stage}: HTTP {response.status_code}")
    if response.headers.get("content-type", "").startswith("application/json"):
        return response.json()
    return None


def verify(client):
    checked(client.post("/api/v1/auth/register", json={
        "email": f"groq-smoke-{uuid4().hex}@example.com",
        "password": secrets.token_urlsafe(32),
    }), 201, "Disposable account registration")
    provider = checked(client.get("/api/v1/investigations/provider"), 200, "Provider configuration")
    if provider["configuration"] != "configured":
        print("CONFIGURED BUT UNVERIFIED — Groq integration is installed. Server key and model are absent.")
        return 2

    demo = checked(client.post("/api/v1/workspace/demo"), 200, "Fictional project creation")
    destructive = demo["scenarios"][1]["snapshot_id"]
    assessment = checked(client.post("/api/v1/risk/analyses", json={
        "before": demo["baseline"], "after": destructive,
    }), 200, "Deterministic assessment")
    endpoint = f"/api/v1/investigations/analyses/{assessment['id']}"
    request = {"consent": False, "consent_version": "investigation-disclosure.v1"}
    checked(client.post(endpoint, json=request), 403, "Consent enforcement")
    probe = checked(client.post("/api/v1/investigations/provider/check"), 200, "Model connection check")
    if probe["availability"] != "available":
        raise RuntimeError("Model connection check: " + probe["availability"])
    request["consent"] = True
    report = checked(client.post(endpoint, json=request), 201, "Live structured inference")
    local_ids = {entry["id"] for entry in report["supporting_evidence"]}
    sources = {entry["id"] for entry in report["retrieved_sources"]}
    references = set(report["summary"]["evidence"])
    if (report["provider"] != "groq" or report["model"] != probe["model"] or not sources
            or not references & local_ids or not references <= local_ids | sources):
        raise RuntimeError("Evidence and provider attribution check failed")
    print(f"VERIFIED — Groq authentication, model, structured inference and grounded citations ({len(sources)} public sources).")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--consent", action="store_true",
                        help="Confirm the target is disposable and authorize sending only its fictional evidence to Groq.")
    parser.add_argument("--ca-file", help="Optional CA certificate for a local HTTPS preview.")
    args = parser.parse_args()
    origin = args.url.rstrip("/")
    parsed = urlsplit(origin)
    if (not args.consent or parsed.scheme not in {"http", "https"}
            or parsed.hostname not in {"127.0.0.1", "localhost", "schemapilot.localhost"}
            or parsed.path or parsed.query or parsed.fragment or parsed.username is not None):
        parser.error("Use an isolated loopback URL and supply --consent.")
    try:
        if args.ca_file:
            import ssl
            verify_tls = ssl.create_default_context(cafile=args.ca_file)
        else:
            verify_tls = True
        with httpx.Client(base_url=origin, verify=verify_tls, trust_env=False, follow_redirects=False,
                          timeout=40, headers={"Origin": origin}) as client:
            try:
                return verify(client)
            finally:
                if client.cookies:
                    client.post("/api/v1/auth/logout")
    except RuntimeError as error:
        print(f"FAILED — {error}")
    except (KeyError, TypeError, ValueError, httpx.HTTPError, OSError) as error:
        print(f"FAILED — {type(error).__name__}. Check the isolated application and provider configuration.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
