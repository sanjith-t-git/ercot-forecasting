"""Minimal client for the ERCOT Public API (data from Dec 11, 2023 onward).

Credentials come from environment variables (a git-ignored .env locally,
GitHub secrets in Actions): ERCOT_API_KEY, ERCOT_USERNAME, ERCOT_PASSWORD.
ID tokens last one hour and cannot be refreshed, so a new one is fetched
when the cached one is close to expiring.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

TOKEN_URL = ("https://ercotb2c.b2clogin.com/ercotb2c.onmicrosoft.com/"
             "B2C_1_PUBAPI-ROPC-FLOW/oauth2/v2.0/token")
CLIENT_ID = "fec253ea-0d06-4272-a5e6-b478baeecd70"
BASE = "https://api.ercot.com/api/public-reports"

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

# No answer at all (timeout, dropped connection), as opposed to an error reply.
NO_ANSWER = (requests.Timeout, requests.ConnectionError, requests.exceptions.ChunkedEncodingError)


class ErcotAPI:
    def __init__(self) -> None:
        missing = [k for k in ("ERCOT_API_KEY", "ERCOT_USERNAME", "ERCOT_PASSWORD")
                   if not os.environ.get(k)]
        if missing:
            raise RuntimeError(f"missing settings: {', '.join(missing)}")
        self._token: str | None = None
        self._token_time = 0.0
        self.session = requests.Session()
        self._last_call = 0.0

    MIN_INTERVAL = 2.1  # seconds between calls: stays under ERCOT's ~30 requests/minute limit
    MAX_NO_ANSWER = 4  # give up on a call after this many timeouts or dropped connections

    def _id_token(self) -> str:
        if self._token and time.time() - self._token_time < 50 * 60:
            return self._token
        r = requests.post(TOKEN_URL, data={
            "username": os.environ["ERCOT_USERNAME"],
            "password": os.environ["ERCOT_PASSWORD"],
            "grant_type": "password",
            "scope": f"openid {CLIENT_ID} offline_access",
            "client_id": CLIENT_ID,
            "response_type": "id_token",
        }, timeout=60)
        if r.status_code != 200:
            # Never echo the request; only the server's error code.
            err = r.json().get("error_description", "")[:200] if r.headers.get(
                "content-type", "").startswith("application/json") else ""
            raise RuntimeError(f"token request failed ({r.status_code}): {err}")
        self._token = r.json()["id_token"]
        self._token_time = time.time()
        return self._token

    def get(self, path: str, **params) -> dict:
        no_answer = 0
        for attempt in range(8):
            wait = self.MIN_INTERVAL - (time.time() - self._last_call)
            if wait > 0:
                time.sleep(wait)
            self._last_call = time.time()
            try:
                r = self.session.get(f"{BASE}/{path.lstrip('/')}", params=params, timeout=120,
                                     headers={"Ocp-Apim-Subscription-Key": os.environ["ERCOT_API_KEY"],
                                              "Authorization": f"Bearer {self._id_token()}"})
            except NO_ANSWER:  # from the data request or the sign-in
                no_answer += 1
                if no_answer == self.MAX_NO_ANSWER or attempt == 7:
                    raise
                time.sleep(10 * no_answer)
                continue
            if r.status_code == 429 or r.status_code >= 500:  # rate limited or busy: back off
                retry_after = r.headers.get("Retry-After")
                time.sleep(float(retry_after) if retry_after and retry_after.isdigit()
                           else min(120, 5 * 2 ** attempt))
                continue
            r.raise_for_status()
            return r.json()
        r.raise_for_status()
        return {}
