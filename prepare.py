import json, re, math, shutil, html
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT=Path(__file__).parent
OUT=ROOT/'dist'
(OUT/'assets').mkdir(parents=True,exist_ok=True)
for f in (ROOT.parent/'figma-assets').iterdir():
    if f.suffix in ['.jpg','.svg']: shutil.copyfile(f,OUT/'assets'/f.name)
shutil.copyfile(Path('C:/Windows/Fonts/NotoSansKR-VF.ttf'),OUT/'assets/NotoSansKR.ttf')
places=json.loads((ROOT/'research-places.json').read_text(encoding='utf-8'))
base='https://www.bdai.co.kr/company/campus/?school=soongsil&cat=food&place='
dc='https://www.diningcode.com/profile.php?rid='
# Only verifiable listing facts; no imported user ratings or invented reviews.
configs=[
 ('6454','goreng','고렝','아시안','쌀국수 · 팟타이','ramen',11000,[['팟타이',11000],['카오팟',11000],['왕갈비 쌀국수',15000]],dc+'I5fauK5zG7xk','월–토 11:00–21:00 · 휴게 15:00–17:00','쌀국수부터 볶음면까지, 동남아 메뉴가 생각나는 날.'),
 ('1213','burrito','부리또집','간편식','부리또 · 세트','salad',4400,[['단품 부리또',4400],['음료세트',5400],['튀김세트',7600]],dc+'UYu9bTveLzbd',None,'부리또 한 손에 담아 가볍게 고르는 학교 앞 한 끼.'),
 ('6449','ginza','긴자료코 숭실대입구역점','일식','돈까스 · 카레','ramen',14000,[['데미그라스 돈까스',14000],['가츠카레라이스',12000],['데미그라스 돈까스 세트',18000]],dc+'nUk5WjfnVo2e','11:00–21:00 · 휴게 15:00–16:00','돈까스와 카레 중 오늘 먹고 싶은 메뉴를 골라봐요.'),
 ('6453','pasta','뚝배기스파게티','양식','파스타 · 볶음밥','pasta',7000,[['토마토 치즈오븐',7000],['크림 닭다리살',9000],['새우 볶음밥',7500]],dc+'RLTld2HxS6vV',None,'사당로에서 찾는 따뜻한 파스타 한 그릇.'),
 ('6447','shabu','샤브로21 숭실대','한식','1인 샤브샤브','salad',8000,[['샤브로21 샤브샤브',8000],['얼큰 샤브샤브',9000],['미소 샤브샤브',9000]],'https://www.daangn.com/kr/local-profile/샤브로21-숭실대-8vfo98vgkycm/',None,'혼자서도 고를 수 있는 1인 샤브샤브 메뉴.'),
 ('6446','hecbob','핵밥 숭실대점','일식','덮밥 · 소바','salad',10900,[['고기듬뿍덮밥',10900],['매운부타덮밥',11900],['마제소바',11900]],dc+'bm8WxbiTAbc7',None,'덮밥과 소바로 고르는 든든한 한 끼.'),
 ('1208','seolssam','설쌈냉면','한식','냉면','ramen',None,[['냉면',None]],dc+'iLs01UHtdiel',None,'시원한 면 요리를 찾는 날, 사당로의 냉면집.'),
 ('1209','myeon','면식당 상도점','일식','면 요리','ramen',None,[],base+'1209',None,'사당로 24에 있는 일식 식당. 메뉴는 매장 안내를 확인해요.'),
 ('1218','phomin','베트남식당 퍼민','아시안','베트남 음식','ramen',None,[],base+'1218',None,'사당로에서 찾아보는 베트남 음식점.'),
 ('6451','subway','써브웨이 숭실대점','간편식','샌드위치 · 샐러드','salad',None,[],base+'6451',None,'샌드위치나 샐러드로 가볍게 고르는 한 끼.'),
 ('1207','mcdonalds','맥도날드 숭실대점','간편식','버거','burger',None,[],base+'1207',None,'사당로에서 찾는 버거 한 끼.'),
 ('1221','mala','샹츠마라 숭실대점','중식','마라탕 · 마라샹궈','ramen',None,[],dc if False else 'https://www.diningcode.com/rank/서울특별시-동작구-사당로-20',None,'매콤한 국물이나 마라샹궈가 생각나는 날.')
]
data=[]
for i,c in enumerate(configs,1):
    sid,id,name,category,kind,image,price,menus,source,hours,desc=c
    p=next(p for p in places if p['sourceId']==sid)
    data.append(dict(id=id,number=i,name=name,category=category,kind=kind,image=image,price=price,menus=[dict(name=n,price=v) for n,v in menus],source=source,locationSource=base+sid,hours=hours,description=desc,address=p['address'],lat=p['lat'],lng=p['lng'],checked='2026-11-25'))
(OUT/'restaurants.js').write_text('window.RESTAURANTS = '+json.dumps(data,ensure_ascii=False,indent=2)+';\n',encoding='utf-8')
(ROOT/'restaurant-research.json').write_text(json.dumps({'checked':'2026-11-25','restaurants':data,'excluded':[{'name':'도쿄라멘3900','reason':'폐점 표시가 있는 출처와 기존 목록이 상충하여 제외','source':'https://polle.com/place/1KXRPQ/도쿄라멘%203900'}],'notes':['가격은 공개 목록에 표시된 참고 가격이며 최신 실판매가를 보장하지 않음','리뷰와 평점은 외부 서비스에서 가져오지 않음','사진은 기존 시안의 음식 예시 이미지이며 실제 매장 사진이 아님','지도 좌표는 BDAI 공개 식당 목록, 도로는 OSM 실데이터']},ensure_ascii=False,indent=2),encoding='utf-8')

# Generate a local map from real OSM geometry, projected at a fixed scale.
osm=ET.parse(ROOT/'research-map.osm').getroot()
nodes={n.attrib['id']:(float(n.attrib['lon']),float(n.attrib['lat'])) for n in osm.findall('node')}
W,H=1100,670
cx,cy=126.9568,37.49555
scale=185000
def project(lon,lat): return (W/2+(lon-cx)*scale*math.cos(math.radians(cy)),H/2-(lat-cy)*scale)
def pts(coords): return ' '.join(f'{x:.1f},{y:.1f}' for x,y in (project(*p) for p in coords))
layers=[[],[],[],[]]
roads=[]
for way in osm.findall('way'):
    tags={t.attrib['k']:t.attrib['v'] for t in way.findall('tag')}
    coordinates=[nodes[n.attrib['ref']] for n in way.findall('nd') if n.attrib['ref'] in nodes]
    if len(coordinates)<2:continue
    p=pts(coordinates)
    if tags.get('landuse') in ['forest','grass','recreation_ground'] or tags.get('leisure') in ['park','pitch'] or tags.get('natural') in ['wood','scrub'] or tags.get('amenity')=='university':
        layers[0].append(f'<polygon points="{p}" fill="#deeadb" stroke="#d4e1d0"/>')
    if tags.get('building') and tags['building']!='no':layers[1].append(f'<polygon points="{p}" fill="#e5e5e0" stroke="#dcddd7" stroke-width=".6"/>')
    h=tags.get('highway')
    if h:
        width={'primary':22,'secondary':19,'tertiary':15,'residential':10,'service':6,'footway':3,'steps':2,'path':2,'pedestrian':6}.get(h,4)
        layers[2].append(f'<polyline points="{p}" fill="none" stroke="#dadbd4" stroke-width="{width+2}" stroke-linecap="round" stroke-linejoin="round"/>')
        layers[3].append(f'<polyline points="{p}" fill="none" stroke="{chr(35)+"ffffff" if width>3 else "#e9eee5"}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"/>')
        if tags.get('name') in ['상도로','사당로']:roads.append((tags['name'],coordinates))
svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="숭실대학교 주변 실제 도로 지도"><rect width="{W}" height="{H}" fill="#f3f3ee"/>'+''.join(''.join(l) for l in layers)
campus_x,campus_y=project(126.9575,37.4963)
svg+=f'<g font-family="Noto Sans KR,Malgun Gothic,sans-serif" fill="#778375" text-anchor="middle"><text x="{campus_x:.1f}" y="{campus_y:.1f}" font-size="24" font-weight="700" fill="#558260">숭실대학교</text><text x="{campus_x:.1f}" y="{campus_y+26:.1f}" font-size="13">SOONGSIL UNIVERSITY</text>'
for road_name in ['상도로','사당로']:
    candidates=[]
    for name,coordinates in roads:
        if name!=road_name:continue
        for a,b in zip(coordinates,coordinates[1:]):
            x1,y1=project(*a);x2,y2=project(*b)
            x,y=(x1+x2)/2,(y1+y2)/2
            if 70<x<W-70 and 60<y<H-60:
                candidates.append((math.hypot(x2-x1,y2-y1),x,y,math.degrees(math.atan2(y2-y1,x2-x1))))
    if candidates:
        _,x,y,angle=max(candidates)
        if angle>90:angle-=180
        if angle<-90:angle+=180
        svg+=f'<text x="{x:.1f}" y="{y-3:.1f}" font-size="14" transform="rotate({angle:.1f} {x:.1f} {y:.1f})">{road_name}</text>'
svg+='</g>'
# Subway point is read from OSM, not fabricated.
station=[]
for n in osm.findall('node'):
    tags={t.attrib['k']:t.attrib['v'] for t in n.findall('tag')}
    if '숭실대입구' in tags.get('name','') and (tags.get('railway')=='station' or tags.get('station')=='subway'):
        station.append(project(float(n.attrib['lon']),float(n.attrib['lat'])))
        break
if station:
    x,y=station[0];svg+=f'<g font-family="Noto Sans KR,Malgun Gothic,sans-serif"><rect x="{x-8:.1f}" y="{y-15:.1f}" width="141" height="31" rx="15" fill="#66742c"/><text x="{x+3:.1f}" y="{y+6:.1f}" font-size="12" fill="white">7  숭실대입구역</text></g>'
svg+='<g transform="translate(1050 35)" font-family="sans-serif" fill="#687166"><path d="M0 30L8 8L16 30L8 25Z"/><text x="8" y="0" font-size="12" text-anchor="middle">N</text></g></svg>'
(OUT/'assets/campus-map.svg').write_text(svg,encoding='utf-8')
for r in data:
    x,y=project(r['lng'],r['lat']);r['mapX']=round(x/W*100,3);r['mapY']=round(y/H*100,3)
(OUT/'restaurants.js').write_text('window.RESTAURANTS = '+json.dumps(data,ensure_ascii=False,indent=2)+';\n',encoding='utf-8')
offsets={'goreng':(0,4),'burrito':(-3,-3),'ginza':(0,-7),'pasta':(5,-2),'shabu':(-5,5),'hecbob':(1,8),'seolssam':(-1,-10),'myeon':(8,6),'phomin':(3,-3),'subway':(-5,-3),'mcdonalds':(7,-8),'mala':(-1,12)}
static_map=svg.replace('height="670" viewBox="0 0 1100 670"','height="1030" viewBox="0 0 1100 1030"',1).removesuffix('</svg>')
for r in data:
    dx,dy=offsets[r['id']];x,y=r['mapX']*11,r['mapY']*6.7;px,py=x+dx*11,y+dy*6.7
    static_map+=f'<g font-family="Noto Sans KR,Malgun Gothic,sans-serif"><line x1="{x}" y1="{y}" x2="{px}" y2="{py}" stroke="#e9582a" stroke-width="2"/><circle cx="{x}" cy="{y}" r="3" fill="#e9582a"/><circle cx="{px}" cy="{py}" r="18" stroke="white" stroke-width="3" fill="#e9582a"/><text x="{px}" y="{py+5}" text-anchor="middle" font-size="14" font-weight="700" fill="white">{r["number"]}</text></g>'
static_map+='<rect x="0" y="670" width="1100" height="360" fill="white"/><g font-family="Noto Sans KR,Malgun Gothic,sans-serif"><text x="32" y="711" font-size="24" font-weight="700" fill="#e9582a">숭실한끼 · 학교 앞 한 끼 지도</text><text x="32" y="739" font-size="13" fill="#737a83">주소·좌표를 확인한 식당 12곳 · 2026.11.25 조사</text>'
for i,r in enumerate(data):
    x,y=32+(i%3)*357,778+(i//3)*48
    static_map+=f'<text x="{x}" y="{y}" font-size="14" fill="#e9582a" font-weight="700">{r["number"]:02}</text><text x="{x+29}" y="{y}" font-size="14" fill="#242a30">{html.escape(r["name"])}</text><text x="{x+29}" y="{y+19}" font-size="11" fill="#737a83">{html.escape(r["address"].replace("서울특별시 동작구 ",""))}</text>'
static_map+='<text x="32" y="995" font-size="11" fill="#737a83">위치 좌표: BDAI · 지도 데이터 © OpenStreetMap contributors (ODbL)</text><text x="32" y="1015" font-size="11" fill="#737a83">연결선 끝이 원래 참고 좌표입니다. 정확한 출입구·영업 여부는 방문 전에 매장 지도에서 확인해주세요.</text></g></svg>'
(OUT/'assets/soongsil-food-map.svg').write_text(static_map,encoding='utf-8')
print(json.dumps({'restaurants':len(data),'mapBytes':len(svg),'coordinateBounds':[[r['name'],r['mapX'],r['mapY']] for r in data]},ensure_ascii=False))
