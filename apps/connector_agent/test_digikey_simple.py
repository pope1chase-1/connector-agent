#!/usr/bin/env python3
import os
import sys
import time
import requests

# --- Digi-Key credentials ---
CLIENT_ID = os.environ.get("DIGIKEY_CLIENT_ID")
CLIENT_SECRET = os.environ.get("DIGIKEY_CLIENT_SECRET")
TOKEN_URL = "https://api.digikey.com/v1/oauth2/token"
SEARCH_URL = "https://api.digikey.com/products/v4/search/keyword"

if not CLIENT_ID or not CLIENT_SECRET:
    print("Error: DIGIKEY_CLIENT_ID or DIGIKEY_CLIENT_SECRET not set in environment")
    sys.exit(1)

# --- Token management ---
_token_cache = {"access_token": None, "expires_at": 0}

def get_access_token():
    now = time.time()
    if _token_cache["access_token"] and now < _token_cache["expires_at"]:
        return _token_cache["access_token"]

    data = {"grant_type": "client_credentials"}
    r = requests.post(TOKEN_URL, auth=(CLIENT_ID, CLIENT_SECRET), data=data)
    if r.status_code != 200:
        print(f"Token request failed: {r.status_code} {r.text}")
        sys.exit(1)

    token_info = r.json()
    _token_cache["access_token"] = token_info["access_token"]
    _token_cache["expires_at"] = now + token_info.get("expires_in", 600) - 10
    return _token_cache["access_token"]

# --- Keyword search function ---
def keyword_search(keywords, limit=5, offset=0, site="US", language="en", currency="USD"):
    access_token = get_access_token()
    headers = {
        "Authorization": f"Bearer {access_token}",
        "X-DIGIKEY-Client-Id": CLIENT_ID,
        "X-DIGIKEY-Locale-Site": site,
        "X-DIGIKEY-Locale-Language": language,
        "X-DIGIKEY-Locale-Currency": currency,
        "Content-Type": "application/json"
    }
    payload = {"Keywords": keywords, "Limit": limit, "Offset": offset}
    r = requests.post(SEARCH_URL, headers=headers, json=payload)
    if r.status_code != 200:
        print(f"Search failed: {r.status_code} {r.text}")
        sys.exit(1)
    return r.json().get("Products", [])

# --- Test ---
if __name__ == "__main__":
    query = "JST XH 6POS"
    results = keyword_search(query, limit=5, site="US")
    print(f"Found {len(results)} products for query '{query}':\n")
    for p in results:
        print(p.get("Manufacturer", {}).get("Name"), "-", p.get("DigiKeyPartNumber"))
