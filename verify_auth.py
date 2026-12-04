"""로그인·계정 분리 검증: python verify_auth.py"""
import json
import uuid

from verify_common import Api, save_result

api = Api('hankki-auth-test-')
password = 'Test-' + str(uuid.uuid4())
checks = []

guest = api.call('/api/session')
assert guest.data['user'] is None and guest.data['favorites'] == [] and guest.data['reviews'] == []
api.call('/api/favorites', 'PUT', body={'favorites': ['pasta']}, expected=401)
a = api.call('/api/register', 'POST', body={'username': 'tester_a', 'displayName': '테스터A', 'password': password},
             expected=201)
set_cookie = a.response.headers.get('Set-Cookie')
assert 'HttpOnly' in set_cookie and 'SameSite=Strict' in set_cookie
assert 'passwordHash' not in json.dumps(a.data) and 'salt' not in json.dumps(a.data)
aid = a.id
api.call('/api/favorites', 'PUT', cookie=a.cookie, account=aid, body={'favorites': ['pasta', 'goreng']})
api.call('/api/reviews', 'POST', cookie=a.cookie, account=aid, expected=201,
         body={'restaurantId': 'pasta', 'rating': 5, 'body': '계정 A에서 작성한 테스트용 리뷰입니다.',
               'author': '다른 사람', 'userId': 'tamper'})
assert api.call('/api/session', cookie=a.cookie).data['reviews'][0]['author'] == '테스터A'
api.call('/api/logout', 'POST', cookie=a.cookie, account=aid, body={})
old = api.call('/api/session', cookie=a.cookie)
assert old.data['user'] is None and len(old.data['reviews']) == 1 and old.data['reviews'][0]['canDelete'] is False
api.call('/api/favorites', 'PUT', cookie=a.cookie, account=aid, body={'favorites': []}, expected=401)
checks.append('Guest private writes blocked; logout invalidates old session.')

b = api.call('/api/register', 'POST', body={'username': 'tester_b', 'displayName': '테스터B', 'password': password},
             expected=201)
bid = b.id
assert b.data['favorites'] == [] and len(b.data['reviews']) == 1 and b.data['reviews'][0]['canDelete'] is False
api.call('/api/favorites', 'PUT', cookie=b.cookie, account=bid, body={'favorites': ['subway'], 'userId': aid})
api.call('/api/favorites', 'PUT', cookie=b.cookie, account=aid, body={'favorites': ['ginza']}, expected=409)
api.call('/api/logout', 'POST', cookie=b.cookie, account=aid, body={}, expected=409)
b_after = api.call('/api/session', cookie=b.cookie)
assert b_after.data['favorites'] == ['subway'] and len(b_after.data['reviews']) == 1
checks.append('B favorites start empty while reviews are public; spoofed user IDs and stale account requests '
              'cannot change another account.')

api.call('/api/login', 'POST', body={'username': 'tester_a', 'password': 'wrong-password'}, expected=401)
api.call('/api/register', 'POST', body={'username': 'TESTER_A', 'displayName': '중복', 'password': password},
         expected=409)
a_again = api.call('/api/login', 'POST', body={'username': 'TESTER_A', 'password': password})
assert a_again.id == aid and a_again.data['favorites'] == ['pasta', 'goreng'] and len(a_again.data['reviews']) == 1
checks.append('Wrong password and duplicate IDs rejected; A login restores private favorites and own review permissions.')

api.call('/api/favorites', 'PUT', cookie=a_again.cookie, account=aid, body={'favorites': ['invalid-restaurant']},
         expected=400)
api.call('/api/reviews', 'POST', cookie=a_again.cookie, account=aid, expected=400,
         body={'restaurantId': 'pasta', 'rating': 7, 'body': '유효하지 않은 평점 테스트입니다.'})
api.call('/api/favorites', 'PUT', cookie=a_again.cookie, account=aid, body={'favorites': []},
         headers={'Origin': 'https://example.com'}, expected=403)
for url in ['/.data/accounts.json', '/hankki_server.py', '/server.py', '/api/users']:
    assert api.fetch(url).status_code == 404, url
db = api.database()
assert password not in json.dumps(db)
assert db['users'][0]['salt'] != db['users'][1]['salt']
assert db['users'][0]['passwordHash'] != db['users'][1]['passwordHash']
checks.append('Input validation, cross-origin protection, private data paths, distinct salted hashes verified.')

api.restart()
a_restart = api.call('/api/login', 'POST', body={'username': 'tester_a', 'password': password})
assert a_restart.data['favorites'] == ['pasta', 'goreng'] and len(a_restart.data['reviews']) == 1
b_restart = api.call('/api/login', 'POST', body={'username': 'tester_b', 'password': password})
assert b_restart.data['favorites'] == ['subway'] and len(b_restart.data['reviews']) == 1
assert b_restart.data['reviews'][0]['canDelete'] is False
checks.append('Server restart preserves shared reviews and separate favorites; sessions require reauthentication.')

save_result('auth-test-results.json', checks)
