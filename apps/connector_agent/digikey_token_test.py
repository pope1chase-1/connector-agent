import requests

CLIENT_ID = "zXfsBu87hAurFDgA3aFGEqamZ44AnZIdxWHA4zoAEOitASsr"
CLIENT_SECRET = "qh5g7kbwGdgnlHEG3MiRxhuRLoF5e47H2npnOVfVKOupibEph3mPIM8zn6LPXBYn"

TOKEN_URL = "https://api.digikey.com/v1/oauth2/token"

data = {
    "grant_type": "client_credentials",
    "client_id": CLIENT_ID,
    "client_secret": CLIENT_SECRET,
}

headers = {
    "Content-Type": "application/x-www-form-urlencoded"
}

r = requests.post(TOKEN_URL, data=data, headers=headers)

print("STATUS:", r.status_code)
print("BODY:", r.text)
