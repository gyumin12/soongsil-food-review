"""사진 파일 저장 검증: python verify_photo_storage.py

사진이 .data/photos에 파일로 저장되고 accounts.json에는 경로만 남는지,
교체·삭제 때 예전 파일이 정리되는지, 예전 base64 기록이 자동으로 파일로 옮겨지는지 확인합니다.
"""
import base64
import json
import os
import uuid

from verify_common import Api, data_url, read_asset, save_result

api = Api('hankki-photos-')
photo_dir = os.path.join(api.directory, 'photos')
password = 'QA-' + str(uuid.uuid4())
checks = []
payload = {'name': '사진 저장 검증 식당', 'category': '한식', 'address': '서울특별시 동작구 상도로61길 23', 'kind': '국밥',
           'menu': '국밥', 'price': 9000, 'image': 'salad', 'lat': 37.495058, 'lng': 126.956241}


def photo_files():
    return sorted(os.listdir(photo_dir)) if os.path.isdir(photo_dir) else []


def stored(restaurant_id):
    return next(r for u in api.database()['users'] for r in (u.get('restaurants') or []) if r['id'] == restaurant_id)


def file_bytes(record):
    with open(os.path.join(api.directory, record['path']), 'rb') as file:
        return file.read()


ramen, pasta = read_asset('ramen.jpg'), read_asset('pasta.jpg')
a = api.call('/api/register', 'POST', body={'username': 'photo_a', 'displayName': '사진A', 'password': password},
             expected=201)

# 1. 등록: 파일 저장 + JSON에는 경로만
restaurant = api.call('/api/restaurants', 'POST', user=a, body=dict(payload, photoData=data_url(ramen)),
                      expected=201).data['restaurant']
record = stored(restaurant['id'])['photo']
assert set(record) == {'type', 'path'} and record['type'] == 'image/jpeg' and record['path'].startswith('photos/')
assert file_bytes(record) == ramen and photo_files() == [record['path'][len('photos/'):]]
with open(api.database_path(), encoding='utf-8') as file:
    assert 'base64' not in file.read()
assert api.fetch(restaurant['photoUrl']).data == ramen
assert api.fetch('/.data/photos/' + photo_files()[0]).status_code == 404
api.call('/api/restaurants', 'POST', user=a, body=dict(payload, photoData=data_url(pasta)), expected=409)
assert len(photo_files()) == 1
checks.append('Photos are saved as image files under .data/photos; accounts.json keeps only type and path; '
              'failed registrations leave no stray files and the photo folder is not publicly served.')

# 2. 수정: 유지·교체·삭제
endpoint = '/api/restaurants/' + restaurant['id']
api.call(endpoint, 'PUT', user=a, body=dict(payload, description='사진은 그대로'))
assert stored(restaurant['id'])['photo'] == record and len(photo_files()) == 1
api.call(endpoint, 'PUT', user=a, body=dict(payload, photoData=data_url(pasta)))
replaced = stored(restaurant['id'])['photo']
assert replaced['path'] != record['path'] and file_bytes(replaced) == pasta
assert photo_files() == [replaced['path'][len('photos/'):]]
assert api.fetch(restaurant['photoUrl']).data == pasta
api.call(endpoint, 'PUT', user=a, body=dict(payload, removePhoto=True))
assert stored(restaurant['id'])['photo'] is None and photo_files() == []
assert api.fetch(restaurant['photoUrl']).status_code == 404
checks.append('Keeping a photo reuses its file; replacing or removing a photo deletes the old file.')

# 3. 식당 삭제: 사진 파일도 삭제
api.call(endpoint, 'PUT', user=a, body=dict(payload, photoData=data_url(ramen)))
assert len(photo_files()) == 1
api.call(endpoint, 'DELETE', user=a)
assert photo_files() == []
checks.append('Deleting a restaurant deletes its photo file.')

# 4. 예전 base64 기록 자동 이전 + 남은 파일 정리
legacy = api.call('/api/restaurants', 'POST', user=a, body=dict(payload, name='예전 사진 식당'),
                  expected=201).data['restaurant']
db = api.database()
for user in db['users']:
    for r in user.get('restaurants') or []:
        if r['id'] == legacy['id']:
            r['photo'] = {'type': 'image/jpeg', 'base64': base64.b64encode(ramen).decode('ascii')}
with open(api.database_path(), 'w', encoding='utf-8') as file:
    json.dump(db, file, ensure_ascii=False)
os.makedirs(photo_dir, exist_ok=True)
orphan = os.path.join(photo_dir, uuid.uuid4().hex + '.jpg')
leftover = os.path.join(photo_dir, uuid.uuid4().hex + '.png.tmp')
unrelated = os.path.join(photo_dir, 'keep-me.txt')
for path in [orphan, leftover, unrelated]:
    with open(path, 'wb') as file:
        file.write(b'test')
api.restart()
migrated = stored(legacy['id'])['photo']
assert set(migrated) == {'type', 'path'} and file_bytes(migrated) == ramen
with open(api.database_path(), encoding='utf-8') as file:
    assert 'base64' not in file.read()
assert api.fetch('/api/restaurants/%s/photo' % legacy['id']).data == ramen
assert not os.path.exists(orphan) and not os.path.exists(leftover) and os.path.exists(unrelated)
api.restart()
assert stored(legacy['id'])['photo'] == migrated and file_bytes(migrated) == ramen
checks.append('Old base64 photos in accounts.json are moved to files on startup; unreferenced photo files and '
              'unfinished temporary files are cleaned up while unrelated files are kept.')

save_result('photo-test-results.json', checks)
