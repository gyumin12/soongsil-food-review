"""숭실한끼 백엔드 (Flask)

기존 Node.js 서버(auth-server.mjs)와 같은 기능을 Flask로 구현합니다.
- dist 폴더의 정적 파일 제공
- 회원가입·로그인·로그아웃 (scrypt 비밀번호 해시, HttpOnly 세션 쿠키)
- 공개 리뷰 작성·삭제, 계정별 즐겨찾기
- 식당 직접 등록·수정·삭제와 사진 업로드
데이터는 .data/accounts.json 한 파일에 저장하며, 기존 Node 버전의 파일을 그대로 읽습니다.
"""
import base64
import binascii
import copy
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import threading
import time
import unicodedata
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote

from flask import Flask, Response, request, send_file
from werkzeug.exceptions import HTTPException

ROOT = Path(__file__).resolve().parent
BASE = str(ROOT / 'dist')

COOKIE_NAME = 'hankki_session'
SESSION_SECONDS = 8 * 60 * 60
LOGIN_WINDOW_SECONDS = 10 * 60
LOGIN_MAX_ATTEMPTS = 10
# Node 버전과 같은 scrypt 설정이라 기존 계정 비밀번호가 그대로 동작합니다.
SCRYPT_OPTIONS = {'n': 32768, 'r': 8, 'p': 3, 'maxmem': 64 * 1024 * 1024, 'dklen': 64}

CONTENT_TYPES = {
    '.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8',
    '.js': 'text/javascript; charset=utf-8', '.svg': 'image/svg+xml', '.jpg': 'image/jpeg',
    '.ttf': 'font/ttf', '.txt': 'text/plain; charset=utf-8', '.json': 'application/json; charset=utf-8',
}
SECURITY_HEADERS = {
    'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'same-origin',
    'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                               "img-src 'self' blob: data:; font-src 'self'; connect-src 'self'; base-uri 'self'; "
                               "form-action 'self'; frame-ancestors 'none'",
}
ALLOWED_HOST = re.compile(r'(?:127\.0\.0\.1|localhost|\[::1\])(?::\d+)?', re.IGNORECASE)
RESTAURANT_CATEGORIES = {'한식', '일식', '중식', '양식', '아시안', '간편식'}
SAMPLE_IMAGES = ['ramen', 'burger', 'pasta', 'salad']
PHOTO_DATA = re.compile(r'data:(image/(?:jpeg|png|webp));base64,([A-Za-z0-9+/]+={0,2})')
CUSTOM_ID = re.compile(r'custom-[a-f0-9-]{36}')
BAD_PERCENT = re.compile(r'%(?![0-9A-Fa-f]{2})')
USERNAME = re.compile(r'[a-z0-9._-]{3,24}')
NOT_FOUND_API = '요청한 기능을 찾을 수 없어요.'


class RequestError(Exception):
    """사용자에게 보여줄 메시지와 HTTP 상태 코드를 가진 오류."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


# ---------------------------------------------------------------------------
# 기본 식당 데이터 (dist/restaurants.js)
# ---------------------------------------------------------------------------
def load_seed_restaurants():
    text = (Path(BASE) / 'restaurants.js').read_text(encoding='utf-8')
    data = text[text.index('=') + 1:].strip()
    return json.loads(re.sub(r';$', '', data))


SEED_RESTAURANTS = load_seed_restaurants()
SEED_IDS = {r['id'] for r in SEED_RESTAURANTS}


# ---------------------------------------------------------------------------
# JavaScript와 같은 규칙으로 값을 다루기 위한 도우미
# ---------------------------------------------------------------------------
def js_length(value):
    """JS의 string.length와 같게 UTF-16 단위로 길이를 셉니다."""
    return len(value.encode('utf-16-le')) // 2


def js_trim(value):
    return re.sub(r'^[\s﻿]+|[\s﻿]+$', '', value)


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def as_integer(value):
    """JS Number.isInteger를 통과하면 int로, 아니면 None을 돌려줍니다."""
    if isinstance(value, bool) or not is_number(value):
        return None
    if isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            return None
        return int(value)
    return value


def js_truthy(value):
    if value is None or value is False or value == '':
        return False
    if is_number(value) and (value == 0 or (isinstance(value, float) and math.isnan(value))):
        return False
    return True


def js_round_3(value):
    """JS Math.round(x*1000)/1000 과 같은 반올림."""
    result = math.floor(value * 1000 + 0.5) / 1000
    return int(result) if result.is_integer() else result


def now_iso():
    """JS Date.toISOString() 형식 (예: 2026-12-02T06:22:11.123Z)."""
    now = datetime.now(timezone.utc)
    return now.strftime('%Y-%m-%dT%H:%M:%S.') + '%03dZ' % (now.microsecond // 1000)


def hash_password(password, salt):
    return hashlib.scrypt(password.encode('utf-8'), salt=salt.encode('utf-8'), **SCRYPT_OPTIONS)


def token_hash(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def username_key(value):
    return js_trim(value).lower() if isinstance(value, str) else ''


# ---------------------------------------------------------------------------
# 공개 응답 형태 (비밀번호 해시·salt·아이디·사진 원본은 내보내지 않음)
# ---------------------------------------------------------------------------
def public_user(user):
    return {'id': user['id'], 'username': user['username'], 'displayName': user['displayName']}


def public_review(review, can_delete=False):
    return {'id': review['id'], 'restaurantId': review['restaurantId'], 'author': review['author'],
            'body': review['body'], 'rating': review['rating'], 'date': review['date'], 'canDelete': can_delete}


def public_restaurant(restaurant, can_edit=False):
    record = {key: value for key, value in restaurant.items() if key != 'photo'}
    record['canEdit'] = can_edit
    record['photoUrl'] = '/api/restaurants/%s/photo' % restaurant['id'] if restaurant.get('photo') else None
    return record


def all_restaurants(db):
    return [r for user in db['users'] for r in (user.get('restaurants') or [])]


def normalize_restaurant(value):
    return re.sub(r'\s', '', unicodedata.normalize('NFC', value)).lower()


def restaurant_key(restaurant):
    """같은 식당인지 비교하는 기준: 공백·대소문자를 무시한 (이름, 주소)."""
    return normalize_restaurant(restaurant['name']), normalize_restaurant(restaurant['address'])


# ---------------------------------------------------------------------------
# 식당 입력값 검증
# ---------------------------------------------------------------------------
def validate_photo(photo_data):
    if not isinstance(photo_data, str):
        raise RequestError(400, '사진 파일을 확인해주세요.')
    match = PHOTO_DATA.fullmatch(photo_data)
    if not match:
        raise RequestError(400, 'JPG·PNG·WebP 사진만 등록할 수 있어요.')
    mime, encoded = match.group(1), match.group(2)
    try:
        data = base64.b64decode(encoded + '=' * (-len(encoded) % 4))
    except (binascii.Error, ValueError):
        data = b''
    if mime == 'image/jpeg':
        valid = data[:3] == b'\xff\xd8\xff'
    elif mime == 'image/png':
        valid = data[:8] == b'\x89PNG\r\n\x1a\n'
    else:
        valid = data[:4] == b'RIFF' and data[8:12] == b'WEBP'
    if not valid or len(data) < 20 or len(data) > 2 * 1024 * 1024:
        raise RequestError(400, '올바른 2MB 이하의 사진을 선택해주세요.')
    # 검증만 하고, 실제 파일 저장은 Store.save_photo가 담당합니다.
    return {'type': mime, 'data': data}


def validate_restaurant(data):
    def clean(key, max_length, min_length=0):
        value = js_trim(data[key]) if isinstance(data.get(key), str) else ''
        if js_length(value) < min_length or js_length(value) > max_length:
            raise RequestError(400, '식당 이름·주소·메뉴 등 입력한 내용을 확인해주세요.')
        return value

    name = clean('name', 60, 2)
    address = clean('address', 160, 5)
    kind = clean('kind', 80, 1)
    menu = clean('menu', 60, 1)
    hours = clean('hours', 160)
    description = clean('description', 600)

    category = data.get('category')
    if not isinstance(category, str) or category not in RESTAURANT_CATEGORIES:
        raise RequestError(400, '음식 종류를 선택해주세요.')

    price = data.get('price')
    if price is not None:
        price = as_integer(price)
        if price is None or price < 0 or price > 1000000:
            raise RequestError(400, '가격은 0~1,000,000원의 정수로 입력해주세요.')

    lat, lng = data.get('lat'), data.get('lng')
    if not is_number(lat) or not is_number(lng) or not math.isfinite(lat) or not math.isfinite(lng):
        raise RequestError(400, '지도에서 식당 위치를 선택해주세요.')
    # 위도·경도를 숭실대 주변 지도(0~100%) 좌표로 변환
    map_x = (550 + (lng - 126.9568) * 185000 * math.cos(37.49555 * math.pi / 180)) / 11
    map_y = (335 - (lat - 37.49555) * 185000) / 6.7
    if map_x < 0 or map_x > 100 or map_y < 0 or map_y > 100:
        raise RequestError(400, '숭실대 주변 지도 영역 안에서 위치를 선택해주세요.')

    image = data.get('image') if data.get('image') in SAMPLE_IMAGES else 'ramen'
    photo = validate_photo(data['photoData']) if js_truthy(data.get('photoData')) else None

    if 'removePhoto' in data and not isinstance(data['removePhoto'], bool):
        raise RequestError(400, '사진 삭제 여부를 확인해주세요.')
    if data.get('removePhoto') and photo:
        raise RequestError(400, '사진 교체와 삭제는 함께 요청할 수 없어요.')

    return {
        'name': name, 'category': category, 'kind': kind, 'image': image, 'price': price,
        'menus': [{'name': menu, 'price': price}], 'hours': hours or None,
        'description': description or '직접 등록한 식당이에요.', 'address': address,
        'lat': lat, 'lng': lng, 'mapX': js_round_3(map_x), 'mapY': js_round_3(map_y), 'photo': photo,
    }


# ---------------------------------------------------------------------------
# 데이터 저장소 (.data/accounts.json)
# ---------------------------------------------------------------------------
class Index:
    """한 시점의 데이터를 빠르게 찾기 위한 색인입니다.

    저장할 때마다 새로 만들어서, 요청을 처리할 때는 목록 전체를 훑지 않고
    아이디·식당 ID로 바로 찾습니다. 색인은 만든 뒤 바꾸지 않습니다.
    """

    def __init__(self, database):
        self.database = database
        self.users_by_id = {}
        self.user_positions = {}    # 계정 ID -> users 목록에서의 위치
        self.users_by_name = {}
        self.restaurants = {}       # 식당 ID -> 식당
        self.owners = {}            # 식당 ID -> 등록한 계정 ID
        self.restaurant_keys = {}   # (이름, 주소) -> 그 식당들의 ID 집합
        self.max_number = len(SEED_RESTAURANTS)
        for position, user in enumerate(database['users']):
            self.users_by_id[user['id']] = user
            self.user_positions[user['id']] = position
            self.users_by_name[user['username']] = user
            for restaurant in user.get('restaurants') or []:
                self.restaurants[restaurant['id']] = restaurant
                self.owners[restaurant['id']] = user['id']
                self.restaurant_keys.setdefault(restaurant_key(restaurant), set()).add(restaurant['id'])
                if as_integer(restaurant.get('number')) is not None:
                    self.max_number = max(self.max_number, restaurant['number'])

    def has_restaurant(self, restaurant_id):
        return isinstance(restaurant_id, str) and (restaurant_id in SEED_IDS or restaurant_id in self.restaurants)

    def is_duplicate(self, values, exclude_id=None):
        return any(other != exclude_id for other in self.restaurant_keys.get(restaurant_key(values), ()))


PHOTO_EXTENSIONS = {'image/jpeg': '.jpg', 'image/png': '.png', 'image/webp': '.webp'}
PHOTO_FILENAME = re.compile(r'[0-9a-f]{32}\.(?:jpg|png|webp)')


class Store:
    """accounts.json과 식당 사진 폴더(.data/photos)를 함께 관리합니다.

    사진은 이미지 파일로 저장하고, JSON에는 {"type": "image/jpeg", "path": "photos/<파일>"}처럼
    파일 형식과 경로만 기록합니다.
    """

    def __init__(self, data_dir):
        self.data_dir = os.path.abspath(data_dir)
        self.path = os.path.join(self.data_dir, 'accounts.json')
        self.photo_dir = os.path.join(self.data_dir, 'photos')
        self.lock = threading.Lock()
        database = {'version': 1, 'users': []}
        if os.path.exists(self.path):
            with open(self.path, encoding='utf-8') as file:
                database = json.load(file)
            if database.get('version') != 1 or not isinstance(database.get('users'), list):
                raise ValueError('Invalid account database')
        self.index = Index(database)
        self._repair_map_numbers()
        self._migrate_base64_photos()
        self._remove_orphan_photos()
        self.index = Index(database)

    @property
    def database(self):
        return self.index.database

    # ----- 사진 파일 -----
    def save_photo(self, photo):
        """검증된 사진을 새 파일로 저장하고 JSON에 넣을 기록을 돌려줍니다."""
        os.makedirs(self.photo_dir, mode=0o700, exist_ok=True)
        filename = uuid.uuid4().hex + PHOTO_EXTENSIONS[photo['type']]
        target = os.path.join(self.photo_dir, filename)
        temp = target + '.tmp'
        with open(temp, 'wb') as file:
            file.write(photo['data'])
        os.replace(temp, target)
        return {'type': photo['type'], 'path': 'photos/' + filename}

    def photo_file(self, record):
        """JSON의 사진 기록을 실제 파일 경로로 바꿉니다. photos 폴더 밖은 거부합니다."""
        path = (record or {}).get('path')
        if not isinstance(path, str) or not path.startswith('photos/'):
            return None
        filename = path[len('photos/'):]
        if not PHOTO_FILENAME.fullmatch(filename):
            return None
        return os.path.join(self.photo_dir, filename)

    def delete_photos(self, records):
        for record in records:
            target = self.photo_file(record)
            if target:
                try:
                    os.remove(target)
                except OSError:
                    pass  # 이미 없거나 사용 중이면 다음 서버 시작 때 정리합니다.

    def _migrate_base64_photos(self):
        """예전 버전처럼 JSON 안에 base64로 들어 있던 사진을 파일로 옮깁니다."""
        legacy = [r for r in all_restaurants(self.database)
                  if isinstance(r.get('photo'), dict) and 'base64' in r['photo']]
        if not legacy:
            return
        for restaurant in legacy:
            photo = restaurant['photo']
            data = base64.b64decode(photo['base64'] + '=' * (-len(photo['base64']) % 4))
            restaurant['photo'] = self.save_photo({'type': photo['type'], 'data': data})
        # 파일을 모두 쓴 뒤에 JSON을 교체하므로, 중간에 멈춰도 사진이 사라지지 않습니다.
        self._write(self.database)

    def _remove_orphan_photos(self):
        """저장 도중 멈춰서 JSON에 연결되지 않은 사진 파일을 정리합니다."""
        if not os.path.isdir(self.photo_dir):
            return
        used = {self.photo_file(r.get('photo')) for r in all_restaurants(self.database)}
        for name in os.listdir(self.photo_dir):
            target = os.path.join(self.photo_dir, name)
            leftover_temp = name.endswith('.tmp') and PHOTO_FILENAME.fullmatch(name[:-4])
            if (PHOTO_FILENAME.fullmatch(name) and target not in used) or leftover_temp:
                try:
                    os.remove(target)
                except OSError:
                    pass

    @staticmethod
    def _dumps(database):
        return json.dumps(database, ensure_ascii=False, indent=2)

    def _write(self, database):
        """임시 파일에 쓴 뒤 교체해서, 저장 중에 멈춰도 파일이 깨지지 않게 합니다."""
        text = self._dumps(database)
        os.makedirs(self.data_dir, mode=0o700, exist_ok=True)
        temp = self.path + '.tmp'
        with open(temp, 'w', encoding='utf-8') as file:
            file.write(text)
        try:
            os.chmod(temp, 0o600)
        except OSError:
            pass
        os.replace(temp, self.path)
        return text

    def _repair_map_numbers(self):
        """예전 버전에서 계정마다 겹칠 수 있던 지도 번호를 서로 다르게 맞춥니다."""
        used = {r['number'] for r in SEED_RESTAURANTS}
        numbers = [r['number'] if as_integer(r.get('number')) is not None else 0
                   for r in all_restaurants(self.database)]
        next_number = max([len(SEED_RESTAURANTS)] + numbers)
        for restaurant in all_restaurants(self.database):
            number = restaurant.get('number')
            if as_integer(number) is None or number in used:
                next_number += 1
                restaurant['number'] = next_number
            used.add(restaurant['number'])

    def mutate(self, change):
        """복사본(draft)을 수정해 저장한 뒤 교체합니다. 오류가 나면 아무것도 바뀌지 않습니다.

        change(draft, before)에서 before는 수정 전 데이터의 색인이라 중복·존재 확인을 바로 할 수 있습니다.
        전체 데이터를 복사하지 않고 계정 목록만 얕게 복사하며, 실제로 바꿀 계정은
        edit_user()로 그 계정만 복사해서 고칩니다. 나머지 계정은 이전 데이터와 공유합니다.
        """
        with self.lock:
            before = self.index
            draft = dict(before.database, users=list(before.database['users']))
            result = change(draft, before)
            self._write(draft)
            self.index = Index(draft)
            return result


def edit_user(draft, before, user_id):
    """draft에서 이 계정만 복사해 고칠 수 있게 돌려줍니다 (한 번만 복사).

    주의: Store.mutate 안에서는 edit_user로 받은 계정만 수정해야 합니다.
    다른 계정 객체는 현재 데이터와 공유되므로 직접 바꾸면 안 됩니다.
    """
    position = before.user_positions[user_id]
    user = draft['users'][position]
    if user is before.database['users'][position]:
        user = copy.deepcopy(user)
        draft['users'][position] = user
    return user


def view(user, db):
    """화면에 필요한 공개 데이터 + 로그인한 본인의 즐겨찾기."""
    user_id = user['id'] if user else None
    return {
        'user': public_user(user) if user else None,
        'favorites': list(user['favorites']) if user else [],
        'reviews': [public_review(r, owner['id'] == user_id)
                    for owner in db['users'] for r in (owner.get('reviews') or [])],
        'restaurants': [public_restaurant(r, owner['id'] == user_id)
                        for owner in db['users'] for r in (owner.get('restaurants') or [])],
    }


def send(status, data):
    body = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    return Response(body, status=status, headers={'Content-Type': 'application/json; charset=utf-8',
                                                  'Cache-Control': 'no-store'})


def read_json(max_bytes=16384):
    if not request.headers.get('Content-Type', '').lower().startswith('application/json'):
        raise RequestError(415, 'JSON 형식으로 요청해주세요.')
    raw = request.stream.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise RequestError(413, '입력한 내용이 너무 길어요.')

    def reject_constant(_):
        raise ValueError('NaN/Infinity is not JSON')

    try:
        result = json.loads(raw.decode('utf-8') or '{}', parse_constant=reject_constant)
        if not isinstance(result, dict):
            raise ValueError
        return result
    except ValueError:
        raise RequestError(400, '요청 형식을 확인해주세요.')


# ---------------------------------------------------------------------------
# Flask 앱
# ---------------------------------------------------------------------------
def create_app(data_dir=None):
    data_dir = data_dir or os.environ.get('HANKKI_DATA_DIR') or str(ROOT / '.data')
    store = Store(data_dir)
    sessions = {}      # sha256(토큰) -> {'userId', 'expiresAt'}  (서버 메모리에만 보관)
    attempts = {}      # 'IP:아이디' -> {'count', 'reset'}  (로그인 시도 제한)
    state_lock = threading.Lock()
    last_sweep = [time.time()]
    dummy_salt = secrets.token_hex(16)

    app = Flask(__name__, static_folder=None)
    app.config['HANKKI_STORE'] = store  # 검증 스크립트에서 저장소 상태를 확인할 때 사용

    # ----- 세션 -----
    def cookie_token():
        return request.cookies.get(COOKIE_NAME, '')

    def current_user():
        key = token_hash(cookie_token())
        with state_lock:
            session = sessions.get(key)
            if not session:
                return None
            if session['expiresAt'] <= time.time():
                sessions.pop(key, None)
                return None
        return store.index.users_by_id.get(session['userId'])

    def require_user():
        user = current_user()
        if not user:
            raise RequestError(401, '로그인 후 이용해주세요.')
        # 다른 탭에서 계정이 바뀐 뒤 남아 있던 화면의 요청을 막습니다.
        if request.headers.get('X-Hankki-Account') != user['id']:
            raise RequestError(409, '로그인 계정이 변경됐어요. 화면을 다시 불러와주세요.')
        return user

    def start_session(response, user):
        token = secrets.token_hex(32)
        with state_lock:
            sessions.pop(token_hash(cookie_token()), None)
            sessions[token_hash(token)] = {'userId': user['id'], 'expiresAt': time.time() + SESSION_SECONDS}
        response.headers.add('Set-Cookie', '%s=%s; Path=/; HttpOnly; SameSite=Strict; Max-Age=%d'
                             % (COOKIE_NAME, token, SESSION_SECONDS))
        return response

    def limit_attempts(username):
        now = time.time()
        key = '%s:%s' % (request.remote_addr, username)
        with state_lock:
            entry = attempts.get(key)
            if not entry or entry['reset'] <= now:
                entry = {'count': 0, 'reset': now + LOGIN_WINDOW_SECONDS}
            if entry['count'] >= LOGIN_MAX_ATTEMPTS:
                raise RequestError(429, '로그인 시도가 많아요. 잠시 후 다시 시도해주세요.')
            entry['count'] += 1
            attempts[key] = entry

    # ----- 모든 요청 공통 검사 -----
    @app.before_request
    def guard():
        now = time.time()
        if now - last_sweep[0] >= 60:
            last_sweep[0] = now
            with state_lock:
                for k in [k for k, s in sessions.items() if s['expiresAt'] <= now]:
                    del sessions[k]
                for k in [k for k, v in attempts.items() if v['reset'] <= now]:
                    del attempts[k]
        host = request.headers.get('Host', '')
        if not ALLOWED_HOST.fullmatch(host):
            raise RequestError(403, '허용되지 않은 서버 주소입니다.')
        raw_path = (request.environ.get('RAW_URI') or request.environ.get('REQUEST_URI') or '').split('?')[0]
        try:
            if BAD_PERCENT.search(raw_path):
                raise ValueError
            unquote(raw_path, errors='strict')
        except (UnicodeDecodeError, ValueError):
            raise RequestError(400, '주소를 확인해주세요.')
        if request.path.startswith('/api/'):
            if request.method not in ('GET', 'POST', 'PUT', 'DELETE'):
                raise RequestError(405, '지원하지 않는 요청입니다.')
            origin = request.headers.get('Origin')
            # 다른 사이트에서 보낸 요청(CSRF) 차단
            if request.method != 'GET' and (request.headers.get('X-Hankki-Request') != '1'
                                             or (origin and origin != 'http://' + host)):
                raise RequestError(403, '페이지에서 다시 요청해주세요.')
        elif request.method not in ('GET', 'HEAD'):
            raise RequestError(405, '지원하지 않는 요청입니다.')

    @app.after_request
    def security_headers(response):
        for key, value in SECURITY_HEADERS.items():
            response.headers[key] = value
        if request.path.startswith('/api/'):
            response.headers['Cache-Control'] = 'no-store'
        return response

    @app.errorhandler(RequestError)
    def request_error(error):
        return send(error.status, {'error': error.message})

    @app.errorhandler(HTTPException)
    def http_error(error):
        if request.path.startswith('/api/'):
            return send(404, {'error': NOT_FOUND_API})
        if error.code == 405:
            return send(405, {'error': '지원하지 않는 요청입니다.'})
        return send(404, {'error': 'Not found'})

    @app.errorhandler(Exception)
    def unexpected_error(error):
        app.logger.exception(error)
        return send(500, {'error': '저장 중 문제가 생겼어요. 잠시 후 다시 시도해주세요.'})

    # ----- 세션·계정 API -----
    @app.get('/api/session')
    def session_info():
        return send(200, view(current_user(), store.database))

    @app.post('/api/register')
    def register():
        data = read_json()
        username = username_key(data.get('username'))
        display_name = js_trim(data['displayName']) if isinstance(data.get('displayName'), str) else ''
        password = data.get('password')
        limit_attempts(username)
        if not USERNAME.fullmatch(username):
            raise RequestError(400, '아이디는 영문·숫자·._- 조합으로 3~24자 입력해주세요.')
        if js_length(display_name) < 1 or js_length(display_name) > 20:
            raise RequestError(400, '닉네임은 1~20자로 입력해주세요.')
        if not isinstance(password, str) or js_length(password) < 8 or js_length(password) > 128:
            raise RequestError(400, '비밀번호는 8~128자로 입력해주세요.')
        if username in store.index.users_by_name:
            raise RequestError(409, '이미 사용 중인 아이디예요.')
        salt = secrets.token_hex(16)
        password_hash = hash_password(password, salt).hex()

        def change(db, before):
            if username in before.users_by_name:
                raise RequestError(409, '이미 사용 중인 아이디예요.')
            user = {'id': str(uuid.uuid4()), 'username': username, 'displayName': display_name, 'salt': salt,
                    'passwordHash': password_hash, 'createdAt': now_iso(), 'favorites': [], 'reviews': []}
            db['users'].append(user)
            return user

        user = store.mutate(change)
        return start_session(send(201, view(user, store.database)), user)

    @app.post('/api/login')
    def login():
        data = read_json()
        username = username_key(data.get('username'))
        limit_attempts(username)
        password = data.get('password')
        if not isinstance(password, str) or js_length(password) > 128:
            raise RequestError(400, '아이디와 비밀번호를 확인해주세요.')
        user = store.index.users_by_name.get(username)
        # 없는 아이디도 같은 시간이 걸리도록 항상 해시를 계산합니다.
        actual = hash_password(password, user['salt'] if user else dummy_salt)
        expected = bytes.fromhex(user['passwordHash']) if user else bytes(64)
        if not hmac.compare_digest(actual, expected) or not user:
            raise RequestError(401, '아이디 또는 비밀번호가 올바르지 않아요.')
        with state_lock:
            attempts.pop('%s:%s' % (request.remote_addr, username), None)
        return start_session(send(200, view(user, store.database)), user)

    @app.post('/api/logout')
    def logout():
        if current_user():
            require_user()
        with state_lock:
            sessions.pop(token_hash(cookie_token()), None)
        response = send(200, view(None, store.database))
        response.headers.add('Set-Cookie', '%s=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0' % COOKIE_NAME)
        return response

    # ----- 즐겨찾기·리뷰 API -----
    @app.put('/api/favorites')
    def update_favorites():
        user = require_user()
        data = read_json()
        favorites = data.get('favorites')
        index = store.index
        if (not isinstance(favorites, list) or len(favorites) > len(SEED_IDS) + len(index.restaurants)
                or not all(index.has_restaurant(f) for f in favorites)):
            raise RequestError(400, '즐겨찾기 식당 정보를 확인해주세요.')

        def change(draft, before):
            owner = edit_user(draft, before, user['id'])
            if not all(before.has_restaurant(f) for f in favorites):
                raise RequestError(400, '삭제된 식당이 포함되어 있어요. 목록을 다시 확인해주세요.')
            owner['favorites'] = list(dict.fromkeys(favorites))
            return list(owner['favorites'])

        return send(200, {'favorites': store.mutate(change)})

    @app.post('/api/reviews')
    def add_review():
        user = require_user()
        data = read_json()
        rating = as_integer(data.get('rating'))
        body = data.get('body')
        if (not store.index.has_restaurant(data.get('restaurantId')) or rating is None or rating < 1
                or rating > 5 or not isinstance(body, str) or js_length(js_trim(body)) < 10
                or js_length(js_trim(body)) > 1000):
            raise RequestError(400, '식당, 평점, 10~1,000자의 리뷰를 확인해주세요.')
        # 작성자 이름은 요청 값이 아니라 로그인 계정의 닉네임을 사용합니다.
        review = {'id': str(uuid.uuid4()), 'restaurantId': data['restaurantId'], 'author': user['displayName'],
                  'body': js_trim(body), 'rating': rating, 'date': now_iso()}

        def change(draft, before):
            owner = edit_user(draft, before, user['id'])
            if not before.has_restaurant(review['restaurantId']):
                raise RequestError(400, '삭제된 식당에는 리뷰를 남길 수 없어요.')
            owner.setdefault('reviews', []).append(review)

        store.mutate(change)
        return send(201, {'review': public_review(review, True)})

    @app.delete('/api/reviews/<review_id>')
    def delete_review(review_id):
        user = require_user()

        def change(draft, before):
            owner = edit_user(draft, before, user['id'])
            reviews = owner.get('reviews') or []
            index = next((i for i, r in enumerate(reviews) if r['id'] == review_id), -1)
            if index < 0:
                raise RequestError(404, '삭제할 수 있는 내 리뷰를 찾지 못했어요.')
            reviews.pop(index)
            return view(owner, draft)

        return send(200, store.mutate(change))

    # ----- 식당 API -----
    @app.get('/api/restaurants/<restaurant_id>/photo')
    def restaurant_photo(restaurant_id):
        if not CUSTOM_ID.fullmatch(restaurant_id):
            raise RequestError(404, NOT_FOUND_API)
        restaurant = store.index.restaurants.get(restaurant_id)
        target = store.photo_file(restaurant.get('photo')) if restaurant else None
        if not target or not os.path.isfile(target):
            raise RequestError(404, '사진을 찾을 수 없어요.')
        with open(target, 'rb') as file:
            data = file.read()
        return Response(data, status=200, headers={'Content-Type': restaurant['photo']['type'],
                                                   'Cache-Control': 'no-store',
                                                   'Cross-Origin-Resource-Policy': 'same-origin'})

    def commit_with_photo(change, new_photo, obsolete):
        """새 사진 파일을 먼저 저장 → JSON 저장 → 더 이상 쓰지 않는 사진 파일 삭제 순서로 처리합니다.
        JSON 저장이 실패하면 방금 저장한 새 파일을 지워 원래 상태로 되돌립니다."""
        try:
            result = store.mutate(change)
        except Exception:
            if new_photo:
                store.delete_photos([new_photo])
            raise
        store.delete_photos(obsolete)
        return result

    @app.post('/api/restaurants')
    def add_restaurant():
        user = require_user()
        values = validate_restaurant(read_json(3 * 1024 * 1024))
        created_at = now_iso()
        new_photo = store.save_photo(values['photo']) if values['photo'] else None
        values['photo'] = new_photo

        def change(draft, before):
            owner = edit_user(draft, before, user['id'])
            if not owner.get('restaurants'):
                owner['restaurants'] = []
            if len(owner['restaurants']) >= 50:
                raise RequestError(400, '한 계정에 등록할 수 있는 식당은 최대 50곳이에요.')
            if before.is_duplicate(values):
                raise RequestError(409, '같은 이름과 주소의 식당이 이미 있어요. 목록에서 확인해주세요.')
            number = before.max_number + 1
            restaurant = dict(values)
            restaurant.update({'id': 'custom-' + str(uuid.uuid4()), 'number': number, 'custom': True,
                               'createdAt': created_at, 'checked': created_at[:10],
                               'source': 'sources.html#direct-registration',
                               'locationSource': 'sources.html#direct-registration'})
            owner['restaurants'].append(restaurant)
            return public_restaurant(restaurant, True)

        return send(201, {'restaurant': commit_with_photo(change, new_photo, [])})

    @app.route('/api/restaurants/<restaurant_id>', methods=['PUT', 'DELETE'])
    def manage_restaurant(restaurant_id):
        user = require_user()
        if store.index.owners.get(restaurant_id) != user['id']:
            raise RequestError(404, '수정하거나 삭제할 수 있는 내 식당을 찾지 못했어요.')
        data = read_json(3 * 1024 * 1024) if request.method == 'PUT' else None
        values = validate_restaurant(data) if data is not None else None
        new_photo = store.save_photo(values['photo']) if values and values['photo'] else None
        if values:
            values['photo'] = new_photo
        obsolete = []  # 저장이 끝난 뒤 지울 예전 사진 파일

        def change(draft, before):
            del obsolete[:]
            owner = edit_user(draft, before, user['id'])
            restaurants = owner.get('restaurants') or []
            index = next((i for i, r in enumerate(restaurants) if r['id'] == restaurant_id), -1)
            if index < 0:
                raise RequestError(404, '이미 삭제된 식당이에요. 목록을 다시 확인해주세요.')
            if request.method == 'DELETE':
                # 식당과 사진을 지우고, 모든 계정의 관련 리뷰·즐겨찾기도 정리합니다.
                removed = restaurants.pop(index)
                if removed.get('photo'):
                    obsolete.append(removed['photo'])
                for account in list(draft['users']):
                    favorites = account.get('favorites') or []
                    reviews = account.get('reviews') or []
                    if restaurant_id in favorites or any(r['restaurantId'] == restaurant_id for r in reviews):
                        account = edit_user(draft, before, account['id'])
                        account['favorites'] = [f for f in favorites if f != restaurant_id]
                        account['reviews'] = [r for r in reviews if r['restaurantId'] != restaurant_id]
                return view(owner, draft)
            if before.is_duplicate(values, exclude_id=restaurant_id):
                raise RequestError(409, '같은 이름과 주소의 식당을 이미 등록했어요.')
            previous = restaurants[index]
            updated_at = now_iso()
            restaurant = dict(previous)
            restaurant.update(values)
            restaurant['photo'] = None if data.get('removePhoto') else (new_photo or previous.get('photo') or None)
            if previous.get('photo') and restaurant['photo'] is not previous.get('photo'):
                obsolete.append(previous['photo'])  # 사진을 교체하거나 삭제한 경우
            restaurant['updatedAt'] = updated_at
            restaurant['checked'] = updated_at[:10]
            restaurants[index] = restaurant
            return {'restaurant': public_restaurant(restaurant, True)}

        return send(200, commit_with_photo(change, new_photo, obsolete))

    # ----- 정적 파일 (dist 폴더) -----
    @app.get('/', defaults={'filename': ''})
    @app.get('/<path:filename>')
    def static_files(filename):
        pathname = request.path
        if pathname.startswith('/api/'):
            raise RequestError(404, NOT_FOUND_API)
        # 숨김 파일(.data 등)과 상위 폴더 접근을 막습니다.
        if '\0' in pathname or any(part.startswith('.') for part in re.split(r'[\\/]', pathname)):
            raise RequestError(404, 'Not found')
        if pathname.endswith('/'):
            pathname += 'index.html'
        target = os.path.normpath(os.path.join(BASE, '.' + pathname))
        if not target.startswith(BASE + os.sep):
            raise RequestError(403, 'Not found')
        if not os.path.isfile(target):
            raise RequestError(404, 'Not found')
        extension = os.path.splitext(target)[1]
        content_type = CONTENT_TYPES.get(extension, 'application/octet-stream')
        # 파일을 메모리에 통째로 읽지 않고 나눠 보내며, ETag로 바뀌지 않은 파일은 304(본문 없음)로 응답합니다.
        response = send_file(target, mimetype=content_type, conditional=True, etag=True, max_age=None)
        response.headers['Content-Type'] = content_type
        # HTML은 계정 상태를 매번 새로 확인하도록 저장하지 않고,
        # JS·CSS·이미지·글꼴은 브라우저에 두되 쓰기 전에 바뀌었는지 확인(no-cache)합니다.
        response.headers['Cache-Control'] = 'no-store' if extension == '.html' else 'no-cache'
        return response

    return app
