import os
import requests
from pathlib import Path
from requests.auth import HTTPBasicAuth
from dotenv import load_dotenv

# This script tests if all the .env variables are correctly configured

env_file = Path(__file__).parent.parent / ".env"
if env_file.exists():
    load_dotenv(env_file)

username = os.getenv("CONFLUENCE_USERNAME")
api_token = os.getenv("CONFLUENCE_API_TOKEN")
url = os.getenv("CONFLUENCE_URL")
space_key = os.getenv("CONFLUENCE_SPACE_KEY")

auth = HTTPBasicAuth(username, api_token)
r = requests.get(
    f"{url}/wiki/rest/api/space/{space_key}",
    auth=auth
)
print(r.status_code, r.text or "(empty response body)")