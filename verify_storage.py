"""저장 방식 검증: python verify_storage.py

저장할 때 바뀐 계정만 복사하는 방식(copy-on-write)이 안전한지 확인합니다.
- 저장 전 데이터(이전 버전)는 저장 후에도 전혀 바뀌지 않아야 합니다.
- 실패한 요청은 데이터와 파일을 바꾸지 않아야 합니다.
- 빠른 조회용 색인은 파일에서 새로 읽은 데이터와 항상 같아야 합니다.
"""
import json
import uuid

from hankki_server import Index
from verify_common import Api, save_result

api = Api('hankki-storage-')
store = api.app.config['HANKKI_STORE']
password = 'QA-' + str(uuid.uuid4())
checks = []
payload = {'name': '저장 검증 식당', 'category': '한식', 'address': '서울특별시 동작구 상도로61길 23', 'kind': '백반',
           'menu': '백반', 'price': 8000, 'image': 'ramen', 'lat': 37.495058, 'lng': 126.956241}


def frozen(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True)


def index_summary(index):
    return (sorted(index.users_by_id), sorted(index.users_by_name), sorted(index.restaurants),
            sorted(index.owners.items()), sorted((k, sorted(v)) for k, v in index.restaurant_keys.items()),
            index.max_number, sorted(index.user_positions.items()))


def assert_index_matches_file():
    assert index_summary(store.index) == index_summary(Index(api.database()))
    assert frozen(store.database) == frozen(api.database())


users = [api.call('/api/register', 'POST', expected=201,
                  body={'username': 'store_%d' % i, 'displayName': '저장%d' % i, 'password': password}) for i in range(3)]
a, b, c = users
restaurant = api.call('/api/restaurants', 'POST', user=a, body=payload, expected=201).data['restaurant']
api.call('/api/favorites', 'PUT', user=b, body={'favorites': [restaurant['id'], 'goreng']})
api.call('/api/reviews', 'POST', user=c, expected=201,
         body={'restaurantId': restaurant['id'], 'rating': 5, 'body': '저장 방식 검증을 위한 리뷰입니다.'})
assert_index_matches_file()

# 1. 저장해도 이전 버전 데이터는 그대로 (공유 객체를 고치지 않음)
for action in [
    lambda: api.call('/api/favorites', 'PUT', user=a, body={'favorites': ['pasta']}),
    lambda: api.call('/api/reviews', 'POST', user=b, expected=201,
                     body={'restaurantId': 'goreng', 'rating': 4, 'body': '이전 버전이 바뀌지 않는지 확인합니다.'}),
    lambda: api.call('/api/restaurants/' + restaurant['id'], 'PUT', user=a, body=dict(payload, name='이름 변경 식당')),
    lambda: api.call('/api/restaurants/' + restaurant['id'], 'DELETE', user=a),
]:
    previous = store.database
    previous_text = frozen(previous)
    action()
    assert store.database is not previous and frozen(previous) == previous_text
    assert_index_matches_file()
session = api.call('/api/session', user=b).data
assert session['favorites'] == ['goreng'] and all(r['restaurantId'] != restaurant['id'] for r in session['reviews'])
checks.append('Each save builds a new version; earlier versions stay unchanged even when a restaurant deletion '
              'updates other accounts, and the lookup index always matches accounts.json.')

# 2. 실패한 요청은 아무것도 바꾸지 않음
second = api.call('/api/restaurants', 'POST', user=a, body=dict(payload, name='두 번째 식당'), expected=201).data['restaurant']
current, file_text = store.database, open(api.database_path(), encoding='utf-8').read()
api.call('/api/restaurants', 'POST', user=b, body=dict(payload, name='두 번째 식당'), expected=409)
api.call('/api/restaurants/' + second['id'], 'PUT', user=a, body=dict(payload, name='두 번째 식당', price=-5), expected=400)
api.call('/api/restaurants/' + second['id'], 'PUT', user=b, body=payload, expected=404)
api.call('/api/favorites', 'PUT', user=c, body={'favorites': ['없는-식당']}, expected=400)
api.call('/api/register', 'POST', body={'username': 'store_0', 'displayName': '중복', 'password': password}, expected=409)
assert store.database is current and open(api.database_path(), encoding='utf-8').read() == file_text
checks.append('Rejected requests leave both the in-memory data and accounts.json untouched.')

# 3. 재시작 후에도 같은 결과
before_restart = frozen(store.database)
api.restart()
store = api.app.config['HANKKI_STORE']
assert frozen(store.database) == before_restart
assert_index_matches_file()
a = api.call('/api/login', 'POST', body={'username': 'store_0', 'password': password})
new = api.call('/api/restaurants', 'POST', user=a, body=dict(payload, name='재시작 후 식당'), expected=201).data['restaurant']
assert new['number'] == second['number'] + 1
checks.append('After a restart the rebuilt index matches the saved data and new map numbers continue in order.')

save_result('storage-test-results.json', checks)
