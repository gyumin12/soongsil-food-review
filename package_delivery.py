from pathlib import Path
from xml.etree import ElementTree as ET
import json, re, struct, zipfile

root=Path(__file__).parent
dist=root/'dist'
errors=[]
for page in dist.glob('*.html'):
    source=page.read_text(encoding='utf-8')
    for ref in re.findall(r'(?:src|href)="([^"]+)"',source):
        if not ref.startswith(('#','http','data:')) and not (page.parent/ref.split('?')[0]).is_file():
            errors.append(f'{page.name}: missing {ref}')
for filename in ['app.js','styles.css','restaurants.js']:
    text=(dist/filename).read_text(encoding='utf-8')
    if '\ufffd' in text:errors.append(f'{filename}: replacement characters')
for svg in (dist/'assets').glob('*.svg'):ET.parse(svg)
restaurants=json.loads((dist/'restaurants.js').read_text(encoding='utf-8').split('=',1)[1].rstrip().removesuffix(';'))
if len(restaurants)!=12 or len({r['id'] for r in restaurants})!=12:errors.append('Restaurant count/IDs invalid')
for r in restaurants:
    if not 37.49<r['lat']<37.5 or not 126.95<r['lng']<126.96:errors.append('Coordinate outside campus area: '+r['id'])
    if not (dist/'assets'/f'{r["image"]}.jpg').is_file():errors.append('Missing restaurant image: '+r['id'])

# Keep the exact font's embedded copyright and license alongside its binary.
raw=(dist/'assets/NotoSansKR.ttf').read_bytes()
table_count=struct.unpack_from('>H',raw,4)[0]
for i in range(table_count):
    tag,checksum,offset,length=struct.unpack_from('>4sIII',raw,12+16*i)
    if tag==b'name':
        fmt,count,strings=struct.unpack_from('>HHH',raw,offset)
        names=[]
        for j in range(count):
            platform,encoding,lang,nameid,nlength,noffset=struct.unpack_from('>HHHHHH',raw,offset+6+12*j)
            if nameid not in [0,13,14]:continue
            b=raw[offset+strings+noffset:offset+strings+noffset+nlength]
            name=b.decode('utf-16-be' if platform in [0,3] else 'mac_roman',errors='replace')
            if name not in names:names.append(name)
        (dist/'assets/FONT-LICENSE.txt').write_text('\n\n'.join(names),encoding='utf-8')
        break

report={'restaurants':len(restaurants),'html_pages':len(list(dist.glob('*.html'))),'local_assets':len(list((dist/'assets').iterdir())),'checks':['UTF-8 text','Local HTML resource paths','SVG XML validity','12 unique restaurant IDs','Restaurant coordinates in campus area','Nonempty image files','Embedded font license preserved'],'errors':errors}
(root/'static-checks.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
if errors:raise SystemExit('\n'.join(errors))
archive=root.parent/'숭실한끼_웹사이트.zip'
sources=['README.txt','실행하기.cmd','server.mjs','auth-server.mjs','verify-auth.mjs','auth-test-results.json','verify-restaurants.mjs','restaurant-test-results.json','verify-restaurant-management.mjs','management-test-results.json','verify-community.mjs','community-test-results.json','verify-map.mjs','map-test-results.json','prepare.py','restaurant-research.json','research-places.json','research-map.osm','static-checks.json']
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=7) as z:
    for f in dist.rglob('*'):
        if f.is_file():z.write(f,Path('soongsil-hankki')/f.relative_to(root))
    for name in sources:z.write(root/name,Path('soongsil-hankki')/name)
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    report['zip_entries']=len(z.namelist())
    report['zip_bytes']=archive.stat().st_size
print(json.dumps(report,ensure_ascii=False))
