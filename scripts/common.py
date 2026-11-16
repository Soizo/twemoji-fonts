"""Shared repository paths and HTTP helpers."""
import json
import os
import shutil
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = 'jdecked/twemoji'
USER_AGENT = 'twemoji-fonts'


def retry(request):
    for attempt in range(3):
        try:
            return request()
        except HTTPError as error:
            if (error.code < 500 and error.code != 429) or attempt == 2:
                raise
        except (URLError, TimeoutError):
            if attempt == 2:
                raise
        time.sleep(2 ** attempt)


def download(url, destination, timeout=180):
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + '.part')

    def fetch():
        request = Request(url, headers={'User-Agent': USER_AGENT})
        with urlopen(request, timeout=timeout) as response, temporary.open('wb') as output:
            shutil.copyfileobj(response, output)

    retry(fetch)
    temporary.replace(destination)


def api(path, optional=False):
    headers = {'Accept': 'application/vnd.github+json', 'User-Agent': USER_AGENT}
    if token := os.environ.get('GH_TOKEN'):
        headers['Authorization'] = 'Bearer ' + token

    def fetch():
        request = Request('https://api.github.com/' + path, headers=headers)
        with urlopen(request, timeout=90) as response:
            return json.load(response)

    try:
        return retry(fetch)
    except HTTPError as error:
        if optional and error.code == 404:
            return None
        raise
