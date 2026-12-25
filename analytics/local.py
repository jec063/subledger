"""Authenticate a trusted local Compose run without printing a bearer token."""

import sys

import httpx

from analytics.export import main

if __name__ == "__main__":
    if sys.stdin.isatty():
        sys.exit("Pipe the short-lived code from the local identity operator.")
    try:
        response = httpx.post(
            "http://api:8000/api/v1/auth/login",
            json={"code": sys.stdin.readline().strip()},
            trust_env=False,
        )
        response.raise_for_status()
    except httpx.HTTPError:
        sys.exit("Local sign-in failed. Verify the API and request a fresh code.")
    main(response.json()["access_token"])
