"""Read the official GigaChat token balance without making a generation request.

Only numeric balances and their public model/usage labels are printed. OAuth
credentials and access tokens are used by the existing adapter and never logged.
"""
from pathlib import Path
import sys
from urllib.error import HTTPError
from urllib.request import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from safety_games.config import load_config
from safety_games.stage2_verifier import MaxVerifier


def main():
    config = load_config('configs/baseline_v1_3_exploratory.toml')
    client = MaxVerifier(config, allow_live_api=True).client
    client._ensure_token(None)
    request = Request(config.llm.base_url.rstrip('/') + '/balance', headers={
        'Authorization': 'Bearer ' + client._token, 'Accept': 'application/json'})
    try:
        data, _ = client._read_json(request, None)
    except HTTPError as error:
        print('balance_http_status', error.code)
        error.close()
        return 2
    rows = data.get('balance')
    if not isinstance(rows, list):
        print('balance_schema_unrecognized')
        return 2
    for row in rows:
        if not isinstance(row, dict):
            continue
        label = row.get('usage')
        value = row.get('value')
        if isinstance(label, str) and len(label) <= 100 and isinstance(value, (int, float)):
            print('balance', label, value)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
