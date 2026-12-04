"""공개 리뷰·리뷰 삭제 검증: python verify_community.py"""
import json
import uuid

from verify_common import Api, data_url, read_asset, save_result

api = Api('hankki-community-')
password = 'QA-' + str(uuid.uuid4())
checks = []
payload = {'name': '공유 검증 식당', 'category': '한식', 'address': '서울특별시 동작구 상도로61길 23', 'kind': '비빔밥',
           'menu': '비빔밥', 'price': 9000, 'image': 'salad', 'lat': 37.495058, 'lng': 126.956241}


def register(username):
    name = '작성자 A' if username == 'community_a' else '작성자 B'
    return api.call('/api/register', 'POST', body={'username': username, 'displayName': name, 'password': password},
                    expected=201)


def average(reviews):
    return sum(r['rating'] for r in reviews) / len(reviews)


def by_id(items, item_id):
    return next(item for item in items if item['id'] == item_id)


a, b = register('community_a'), register('community_b')
image = read_asset('salad.jpg')
restaurant = api.call('/api/restaurants', 'POST', user=a, body=dict(payload, photoData=data_url(image)),
                      expected=201).data['restaurant']
second = api.call('/api/restaurants', 'POST', user=b, body=dict(payload, name='다른 공유 식당'),
                  expected=201).data['restaurant']
assert second['number'] != restaurant['number']
review_a = api.call('/api/reviews', 'POST', user=a, expected=201,
                    body={'restaurantId': restaurant['id'], 'rating': 5, 'body': '작성자 A가 남긴 모두에게 공개되는 리뷰입니다.',
                          'author': '위조 작성자', 'userId': b.id}).data['review']
review_b = api.call('/api/reviews', 'POST', user=b, expected=201,
                    body={'restaurantId': restaurant['id'], 'rating': 3,
                          'body': '작성자 B가 같은 식당에 남긴 공개 리뷰입니다.'}).data['review']
api.call('/api/favorites', 'PUT', user=a, body={'favorites': [restaurant['id'], 'goreng']})
api.call('/api/favorites', 'PUT', user=b, body={'favorites': [restaurant['id']]})
guest = api.call('/api/session').data
assert guest['user'] is None and guest['favorites'] == [] and len(guest['reviews']) == 2
assert average(guest['reviews']) == 4 and len(guest['restaurants']) == 2
assert all(not r['canDelete'] for r in guest['reviews']) and all(not r['canEdit'] for r in guest['restaurants'])
assert by_id(guest['reviews'], review_a['id'])['author'] == '작성자 A'
text = json.dumps(guest, ensure_ascii=False)
for forbidden in ['passwordHash', 'salt', 'username', a.id, b.id, 'base64']:
    assert forbidden not in text, forbidden
photo = api.fetch(restaurant['photoUrl'])
assert photo.status_code == 200 and photo.data == image
b_view = api.call('/api/session', user=b).data
assert by_id(b_view['reviews'], review_a['id'])['canDelete'] is False
assert by_id(b_view['reviews'], review_b['id'])['canDelete'] is True
assert b_view['favorites'] == [restaurant['id']]
checks.append('Guests and other accounts see all restaurant details/photos/reviews; aggregate ratings use both '
              'accounts; private favorites and credentials remain private.')

deletion = '/api/reviews/' + review_a['id']
api.call(deletion, 'DELETE', expected=401)
api.call(deletion, 'DELETE', user=b, expected=404)
api.call('/api/reviews/' + review_b['id'], 'DELETE', user=a, expected=404)
api.call(deletion, 'DELETE', user=a, headers={'Origin': 'http://example.com'}, expected=403)
api.call(deletion, 'DELETE', user=a, headers={'X-Hankki-Account': b.id}, expected=409)
api.call('/api/reviews', 'POST', expected=401,
         body={'restaurantId': restaurant['id'], 'rating': 5, 'body': '로그인하지 않은 상태에서는 작성할 수 없는 리뷰입니다.'})
deleted = api.call(deletion, 'DELETE', user=a).data
assert [r['id'] for r in deleted['reviews']] == [review_b['id']] and average(deleted['reviews']) == 3
assert deleted['favorites'] == [restaurant['id'], 'goreng'] and len(deleted['restaurants']) == 2
api.call(deletion, 'DELETE', user=a, expected=404)
checks.append('Only the review author can delete; guests, other authors, restaurant owners, stale account headers '
              'and cross-origin requests cannot delete someone else’s review. Deletion updates public review '
              'counts/average.')

logged_out = api.call('/api/logout', 'POST', user=b, body={}).data
assert logged_out['user'] is None and len(logged_out['reviews']) == 1
assert len(logged_out['restaurants']) == 2 and logged_out['favorites'] == []

# 예전 버전 데이터처럼 두 계정의 지도 번호를 일부러 겹치게 만든 뒤 재시작합니다.
legacy = api.database()
legacy['users'][1]['restaurants'][0]['number'] = legacy['users'][0]['restaurants'][0]['number']
with open(api.database_path(), 'w', encoding='utf-8') as file:
    json.dump(legacy, file, ensure_ascii=False)
api.restart()
guest = api.call('/api/session').data
assert len(guest['reviews']) == 1 and not any(r['id'] == review_a['id'] for r in guest['reviews'])
assert len({r['number'] for r in guest['restaurants']}) == 2
a = api.call('/api/login', 'POST', body={'username': 'community_a', 'password': password})
b = api.call('/api/login', 'POST', body={'username': 'community_b', 'password': password})
assert a.data['favorites'] == [restaurant['id'], 'goreng'] and b.data['reviews'][0]['canDelete'] is True
api.call('/api/restaurants/' + restaurant['id'], 'DELETE', user=a)
guest = api.call('/api/session').data
assert len(guest['reviews']) == 0 and len(guest['restaurants']) == 1 and guest['restaurants'][0]['id'] == second['id']
assert api.call('/api/session', user=b).data['favorites'] == []
assert api.call('/api/session', user=a).data['favorites'] == ['goreng']
assert api.fetch(restaurant['photoUrl']).status_code == 404
api.restart()
guest = api.call('/api/session').data
assert len(guest['reviews']) == 0 and len(guest['restaurants']) == 1
checks.append('Legacy account records are public without re-registration; duplicate map numbers repaired; '
              'logout/restart preserve public content and separate favorites; restaurant deletion cleans references '
              'across all accounts.')

save_result('community-test-results.json', checks)
