"""등록 식당 수정·삭제 검증: python verify_restaurant_management.py"""
import uuid

from verify_common import Api, data_url, read_asset, save_result

api = Api('hankki-management-')
password = 'QA-' + str(uuid.uuid4())
checks = []
payload = {'name': '관리 검증 식당', 'category': '양식', 'address': '서울특별시 동작구 상도로61길 23', 'kind': '파스타',
           'menu': '파스타', 'price': 9000, 'hours': '11:00–20:00', 'description': '수정과 삭제 기능을 검증하는 테스트 식당입니다.',
           'image': 'pasta', 'lat': 37.495058, 'lng': 126.956241}


def register(username):
    return api.call('/api/register', 'POST', body={'username': username, 'displayName': username, 'password': password},
                    expected=201)


def photo(url, user, expected=200):
    response = api.fetch(url, cookie=user.cookie)
    assert response.status_code == expected, (url, response.status_code)
    return response.data


a, b = register('manage_a'), register('manage_b')
original_image, replacement = read_asset('ramen.jpg'), read_asset('pasta.jpg')
photo_data = data_url(original_image)
original = api.call('/api/restaurants', 'POST', user=a, body=dict(payload, photoData=photo_data),
                    expected=201).data['restaurant']
endpoint = '/api/restaurants/' + original['id']
other = api.call('/api/restaurants', 'POST', user=a, body=dict(payload, name='유지할 식당'), expected=201).data['restaurant']
b_own = api.call('/api/restaurants', 'POST', user=b, body=dict(payload, name='B의 별도 식당'),
                 expected=201).data['restaurant']
for method in ['PUT', 'DELETE']:
    body = payload if method == 'PUT' else None
    api.call(endpoint, method, body=body, expected=401)
    api.call(endpoint, method, user=b, body=body, expected=404)
    api.call('/api/restaurants/goreng', method, user=a, body=body, expected=404)
    api.call(endpoint, method, user=a, body=body, headers={'Origin': 'http://untrusted.example'}, expected=403)
checks.append('Only the owner can edit/delete; anonymous, other-account, seed and cross-origin requests are rejected.')

api.call('/api/favorites', 'PUT', user=a, body={'favorites': [original['id'], other['id'], 'goreng']})
for restaurant_id in [original['id'], other['id'], 'goreng']:
    api.call('/api/reviews', 'POST', user=a, expected=201,
             body={'restaurantId': restaurant_id, 'rating': 4, 'body': '삭제 범위를 검증하기 위해 작성한 테스트 리뷰입니다.'})
updated_payload = dict(payload, name='수정된 검증 식당', menu='크림 파스타', kind='크림 파스타', price=11000,
                       description='새 소개입니다.', lat=37.4955, lng=126.9565)
edited = api.call(endpoint, 'PUT', user=a, body=updated_payload).data['restaurant']
for key in ['id', 'number', 'createdAt']:
    assert edited[key] == original[key], key
for key in ['name', 'price', 'description', 'lat', 'lng']:
    assert edited[key] == updated_payload[key], key
assert edited['menus'][0]['name'] == '크림 파스타' and edited['updatedAt'] and edited['mapX'] != original['mapX']
assert 'photo' not in edited
assert photo(edited['photoUrl'], a) == original_image
snapshot = api.call('/api/session', user=a).data
assert len(snapshot['reviews']) == 3 and original['id'] in snapshot['favorites']
api.call(endpoint, 'PUT', user=a, body=dict(updated_payload, price=-1), expected=400)
api.call(endpoint, 'PUT', user=a, body=dict(updated_payload, lat=38), expected=400)
api.call(endpoint, 'PUT', user=a, body=dict(updated_payload, name=other['name']), expected=409)
assert api.call('/api/session', user=a).data['restaurants'][0]['name'] == updated_payload['name']
checks.append('Edits preserve ID/number/creation date/photo/reviews/favorites; menu, price and map update; '
              'invalid/duplicate edits do not corrupt data.')

replaced = api.call(endpoint, 'PUT', user=a, body=dict(updated_payload, photoData=data_url(replacement))).data['restaurant']
assert photo(replaced['photoUrl'], a) == replacement
api.call(endpoint, 'PUT', user=a, body=dict(updated_payload, removePhoto=True, photoData=photo_data), expected=400)
removed = api.call(endpoint, 'PUT', user=a, body=dict(updated_payload, removePhoto=True, image='burger')).data['restaurant']
assert removed['photoUrl'] is None and removed['image'] == 'burger'
photo(original['photoUrl'], a, 404)
api.call(endpoint, 'PUT', user=a, body=dict(updated_payload, photoData=photo_data))
checks.append('Photo retention, replacement and explicit removal work independently; removed images are inaccessible.')

api.restart()
restored = api.call('/api/login', 'POST', body={'username': 'manage_a', 'password': password})
assert restored.data['restaurants'][0]['name'] == updated_payload['name']
assert photo(original['photoUrl'], restored) == original_image
deleted = api.call(endpoint, 'DELETE', user=restored).data
assert [r['id'] for r in deleted['restaurants']] == [other['id'], b_own['id']]
assert deleted['favorites'] == [other['id'], 'goreng'] and len(deleted['reviews']) == 2
assert all(r['restaurantId'] != original['id'] for r in deleted['reviews'])
photo(original['photoUrl'], restored, 404)
api.call(endpoint, 'DELETE', user=restored, expected=404)
api.call(endpoint, 'PUT', user=restored, body=payload, expected=404)
new_restaurant = api.call('/api/restaurants', 'POST', user=restored, body=payload, expected=201).data['restaurant']
assert new_restaurant['number'] > other['number'] and new_restaurant['id'] != original['id']
b_login = api.call('/api/login', 'POST', body={'username': 'manage_b', 'password': password})
assert next(r for r in b_login.data['restaurants'] if r['canEdit'])['id'] == b_own['id']
checks.append('Deletion removes only the selected restaurant and its associated photo/reviews/favorites; other '
              'records/accounts remain intact; new map numbers stay unique.')

api.restart()
restored = api.call('/api/login', 'POST', body={'username': 'manage_a', 'password': password})
assert not any(r['id'] == original['id'] for r in restored.data['restaurants'])
assert len(restored.data['restaurants']) == 3 and len(restored.data['reviews']) == 2
assert not any(r['id'] == original['id'] for r in api.database()['users'][0]['restaurants'])
checks.append('Edits and deletions persist across server restarts with no orphaned records.')

save_result('management-test-results.json', checks)
