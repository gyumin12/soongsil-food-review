"""식당 직접 등록 검증: python verify_restaurants.py"""
import uuid

from verify_common import Api, data_url, read_asset, save_result

api = Api('hankki-restaurants-')
password = 'Only-For-QA-' + str(uuid.uuid4())
checks = []
payload = {'name': '검증 식당', 'category': '한식', 'address': '서울특별시 동작구 상도로61길 23', 'kind': '제육덮밥',
           'menu': '제육덮밥', 'price': 8500, 'hours': '11:00–20:00', 'description': '식당 직접 등록 기능을 확인하는 테스트입니다.',
           'image': 'salad', 'lat': 37.495058, 'lng': 126.956241}

api.call('/api/restaurants', 'POST', body=payload, expected=401)
a = api.call('/api/register', 'POST', body={'username': 'restaurant_a', 'displayName': '테스터A', 'password': password},
             expected=201)
for invalid in [{'lat': None}, {'lat': 37.57}, {'price': -1}, {'category': 'invalid'},
                {'photoData': 'data:image/svg+xml;base64,PHN2Zz48L3N2Zz4='}]:
    api.call('/api/restaurants', 'POST', user=a, body=dict(payload, **invalid), expected=400)
checks.append('Anonymous registration, invalid category/price/location/image rejected.')

image = read_asset('ramen.jpg')
restaurant = api.call('/api/restaurants', 'POST', user=a, expected=201,
                      body=dict(payload, userId='another-account', photoData=data_url(image))).data['restaurant']
assert restaurant['id'].startswith('custom-') and restaurant['number'] == 13 and restaurant['custom'] is True
assert 'photo' not in restaurant and restaurant['photoUrl']
assert abs(restaurant['mapX'] - 42.541) < .01 and abs(restaurant['mapY'] - 63.585) < .01
api.call('/api/restaurants', 'POST', user=a, body=payload, expected=409)
api.call('/api/favorites', 'PUT', user=a, body={'favorites': [restaurant['id']]})
api.call('/api/reviews', 'POST', user=a, expected=201,
         body={'restaurantId': restaurant['id'], 'rating': 4, 'body': '직접 등록한 식당에 남기는 기능 확인용 리뷰입니다.'})
own = api.call('/api/session', cookie=a.cookie).data
assert len(own['restaurants']) == 1 and own['favorites'] == [restaurant['id']]
assert own['reviews'][0]['restaurantId'] == restaurant['id']
photo = api.fetch(restaurant['photoUrl'], cookie=a.cookie)
assert photo.status_code == 200 and photo.headers.get('Cache-Control') == 'no-store' and len(photo.data) == len(image)
checks.append('Restaurant, coordinates and photo persist; own custom restaurant supports favorites/reviews.')

b = api.call('/api/register', 'POST', body={'username': 'restaurant_b', 'displayName': '테스터B', 'password': password},
             expected=201)
assert b.data['restaurants'][0]['id'] == restaurant['id'] and b.data['restaurants'][0]['canEdit'] is False
api.call('/api/favorites', 'PUT', user=b, body={'favorites': [restaurant['id']]})
api.call('/api/reviews', 'POST', user=b, expected=201,
         body={'restaurantId': restaurant['id'], 'rating': 4, 'body': '다른 계정에서 공개 식당에 남기는 테스트 리뷰입니다.'})
assert api.fetch(restaurant['photoUrl'], cookie=b.cookie).status_code == 200
assert api.fetch(restaurant['photoUrl']).status_code == 200
api.call('/api/restaurants', 'POST', user=b, body=payload, expected=409)
b_own = api.call('/api/restaurants', 'POST', user=b, body=dict(payload, name='B의 식당'), expected=201).data['restaurant']
assert b_own['id'] != restaurant['id'] and b_own['number'] != restaurant['number']
checks.append('Guest and B see public restaurant/photos; B can review/favorite it; duplicate shared listings are '
              'rejected and map numbers stay unique.')

api.restart()
restored = api.call('/api/login', 'POST', body={'username': 'restaurant_a', 'password': password})
assert restored.data['restaurants'][0]['id'] == restaurant['id'] and len(restored.data['reviews']) == 2
assert restored.data['favorites'] == [restaurant['id']]
without_price = api.call('/api/restaurants', 'POST', user=restored, expected=201,
                         body=dict(payload, name='가격 없는 식당', price=None)).data['restaurant']
assert without_price['price'] is None and without_price['photoUrl'] is None
checks.append('Restart/relogin restores restaurant, image and related records; optional price/photo work.')

save_result('restaurant-test-results.json', checks)
