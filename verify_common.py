"""검증 스크립트 공통 도구: 임시 데이터 폴더로 Flask 앱을 띄우고 API를 호출합니다.

실제 .data 계정은 건드리지 않습니다. 브라우저처럼 쿠키를 자동 저장하지 않고,
요청마다 어떤 계정의 쿠키를 보낼지 직접 지정해 계정 간 데이터 분리를 확인합니다.
"""
import json
import os
import tempfile
from pathlib import Path

from hankki_server import create_app

ROOT = Path(__file__).resolve().parent
ORIGIN = 'http://localhost'


class Result:
    def __init__(self, data, cookie, response):
        self.data = data
        self.cookie = cookie
        self.response = response

    @property
    def id(self):
        return self.data['user']['id']


class Api:
    def __init__(self, prefix):
        self.directory = tempfile.mkdtemp(prefix=prefix)
        self.start()

    def start(self):
        """서버 시작 (같은 데이터 폴더로 다시 부르면 '서버 재시작'과 같습니다)."""
        self.app = create_app(self.directory)
        self.client = self.app.test_client(use_cookies=False)

    restart = start

    def call(self, endpoint, method='GET', body=None, user=None, cookie=None, account=None,
             expected=200, headers=None):
        request_headers = {'Origin': ORIGIN, 'X-Hankki-Request': '1'}
        if body is not None:
            request_headers['Content-Type'] = 'application/json'
        if user is not None:
            cookie, account = user.cookie, user.id
        if cookie:
            request_headers['Cookie'] = cookie
        if account:
            request_headers['X-Hankki-Account'] = account
        request_headers.update(headers or {})
        response = self.client.open(endpoint, method=method, headers=request_headers,
                                    data=None if body is None else json.dumps(body, ensure_ascii=False))
        data = response.get_json(silent=True)
        assert response.status_code == expected, '%s %s: %s %s' % (method, endpoint, response.status_code, data)
        set_cookie = response.headers.get('Set-Cookie')
        return Result(data, set_cookie.split(';')[0] if set_cookie else None, response)

    def fetch(self, url, cookie=None):
        """일반 GET 요청 (사진·정적 파일 확인용)."""
        return self.client.get(url, headers={'Cookie': cookie} if cookie else {})

    def database(self):
        with open(os.path.join(self.directory, 'accounts.json'), encoding='utf-8') as file:
            return json.load(file)

    def database_path(self):
        return os.path.join(self.directory, 'accounts.json')


def read_asset(name):
    return (ROOT / 'dist' / 'assets' / name).read_bytes()


def data_url(image_bytes):
    import base64
    return 'data:image/jpeg;base64,' + base64.b64encode(image_bytes).decode('ascii')


def save_result(filename, checks):
    result = {'passed': True, 'checks': checks}
    (ROOT / filename).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False))
