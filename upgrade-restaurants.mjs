import fs from 'node:fs';
let code=fs.readFileSync('dist/app.js','utf8');
const replace=(before,after)=>{if(!code.includes(before))throw new Error('Missing update target: '+before.slice(0,90));code=code.replace(before,after);};
replace('  const restaurants = window.RESTAURANTS;','  const seedRestaurants=window.RESTAURANTS;\n  let restaurants=[...seedRestaurants];');
replace("'favorites.html','sources.html'].includes(leaf)","'favorites.html','sources.html','add-restaurant.html'].includes(leaf)");
replace('  function authPage()',`  function imageURL(r){return r.photoUrl||'assets/'+r.image+'.jpg';}
  function photoLabel(r){return r.photoUrl?'직접 등록한 사진':'음식 예시 이미지';}
  function infoStamp(r){return r.custom?'직접 등록 · '+new Date(r.createdAt).toLocaleDateString('ko-KR'):'참고 정보 · 11.25 확인';}
  function addRestaurantPage(){currentNav('');document.title='식당 등록 · 숭실한끼';if(!user){loginGate('식당 등록','add-restaurant.html');return;}window.renderRestaurantForm({main,auth,user,restaurants,card,escape,onSessionExpired:reloadAccount});}
  function authPage()`);
const start=code.indexOf('  function card(r)'),end=code.indexOf('  function breadcrumb',start);
if(start<0||end<0)throw new Error('Card function missing');
code=code.slice(0,start)+`  function card(r){return \`<article class="restaurant-card" data-restaurant="\${r.id}"><a class="card-photo" href="\${detailURL(r)}" tabindex="-1" aria-hidden="true"><img src="\${imageURL(r)}" alt="" width="600" height="380" loading="lazy"><span class="photo-label">\${photoLabel(r)}</span>\${r.custom?'<span class="custom-badge">직접 등록</span>':''}</a>\${favoriteButton(r)}<a class="card-info" href="\${detailURL(r)}"><div class="card-category">\${r.category} · \${escape(r.kind)}</div><div class="card-title"><h3>\${escape(r.name)}</h3>\${ratingHTML(r)}</div><p class="card-menu">\${r.menus[0]?\`\${escape(r.menus[0].name)} <strong>\${money(r.menus[0].price)}</strong>\`:escape(r.kind)}</p><p class="card-location"><img src="assets/map-pin.svg" width="14" height="14" alt="">\${escape(r.address.replace('서울특별시 동작구 ',''))}</p></a><div class="card-bottom"><span>\${infoStamp(r)}</span><a href="map.html?id=\${r.id}" aria-label="\${escape(r.name)} 지도에서 보기">지도에서 보기</a></div></article>\`;}
`+code.slice(end);
code=code.replaceAll('src="assets/${r.image}.jpg"','src="${imageURL(r)}"');
code=code.replaceAll('${r.category} · ${r.kind}','${r.category} · ${escape(r.kind)}');
replace('주소·좌표를 확인한 12곳','기본 ${seedRestaurants.length}곳${restaurants.length>seedRestaurants.length?" · 직접 등록 "+(restaurants.length-seedRestaurants.length)+"곳":""}');
replace('식당 좌표: BDAI · 핀 연결선 끝이 참고 위치입니다.','기본 좌표: BDAI · 직접 등록: 사용자 선택 위치 · 연결선 끝이 참고 위치입니다.');
replace('숭실대 주변 식당 12곳. 번호와 이름을 눌러 오늘의 목적지를 골라보세요.','숭실대 주변 식당 ${restaurants.length}곳. 번호와 이름을 눌러 오늘의 목적지를 골라보세요.');
replace('<div class="page-heading"><h1>숭실대 앞, 맛있는 선택.</h1><p>음식 종류와 가격대로 나에게 맞는 식당을 찾아보세요.</p></div>','<div class="page-heading flex-heading"><div><h1>숭실대 앞, 맛있는 선택.</h1><p>음식 종류와 가격대로 나에게 맞는 식당을 찾아보세요.</p></div><a class="btn" href="add-restaurant.html">＋ 식당 등록</a></div>');
replace('alt="음식 예시 이미지. 실제 ${escape(r.name)} 매장 사진은 아닙니다."','alt="${escape(r.photoUrl?r.name+\' 등록 사진\':\'음식 예시 이미지. 실제 매장 사진은 아닙니다.\')}"');
replace('음식 예시 · 실제 매장 사진 아님</span>','${r.photoUrl?"직접 등록한 사진":"음식 예시 · 실제 매장 사진 아님"}</span>');
replace('<span>사당로 · 상도로61길 주변</span>','<span>숭실대학교 주변${r.custom?" · 직접 등록한 식당":""}</span>');
replace('영업시간 · 공개 목록 기준','영업시간 · ${r.custom?"직접 등록 정보":"공개 목록 기준"}');
replace('2026.11.25 자료 확인 · 메뉴와 가격은 변경될 수 있어요.','${r.custom?infoStamp(r):"2026.11.25 자료 확인"} · 메뉴와 가격은 변경될 수 있어요.');
replace('외부 공개 목록의 참고 정보예요. 최신 실판매가는 매장에서 확인해주세요.','${r.custom?"내가 입력한 참고 정보예요.":"외부 공개 목록의 참고 정보예요."} 최신 실판매가는 매장에서 확인해주세요.');
replace('식당 정보 출처 보기</a>','${r.custom?"직접 등록 정보 안내":"식당 정보 출처 보기"}</a>');
replace('${restaurants.map(r=>`<tr><th scope="row">','${seedRestaurants.map(r=>`<tr><th scope="row">');
replace('<section class="source-section"><h2>리뷰와 즐겨찾기</h2>','<section class="source-section" id="direct-registration"><h2>직접 등록한 식당</h2><p>직접 등록한 식당의 이름·주소·메뉴·가격은 등록자가 입력한 정보입니다. 위치는 등록자가 지도에서 선택하며, 별도의 공식 확인을 거친 정보는 아닙니다. 사진을 올린 경우 해당 계정에서만 조회할 수 있습니다. 사진 없이 등록하면 음식 예시 이미지를 표시합니다. 직접 등록한 식당도 로그인 계정별로 분리됩니다.</p></section><section class="source-section"><h2>리뷰와 즐겨찾기</h2>');
replace("'auth.html':authPage};","'auth.html':authPage,'add-restaurant.html':addRestaurantPage};");
replace('user=state.user;favorites=state.favorites.filter', 'user=state.user;restaurants=[...seedRestaurants,...(state.restaurants||[])];validIds.clear();restaurants.forEach(r=>validIds.add(r.id));favorites=state.favorites.filter');
replace('function showLoading(){user=null;favorites=[];reviews=[];', 'function showLoading(){user=null;favorites=[];reviews=[];restaurants=[...seedRestaurants];validIds.clear();restaurants.forEach(r=>validIds.add(r.id));');
fs.writeFileSync('dist/app.js',code);
for(const name of fs.readdirSync('dist').filter(name=>name.endsWith('.html'))){let html=fs.readFileSync('dist/'+name,'utf8');html=html.replace('<script defer src="app.js"></script>','<script defer src="restaurant-form.js"></script><script defer src="app.js"></script>');html=html.replace('<a href="favorites.html" data-nav="favorites">','<a href="add-restaurant.html" data-nav="add">식당 등록</a><a href="favorites.html" data-nav="favorites">');fs.writeFileSync('dist/'+name,html);}
fs.writeFileSync('dist/add-restaurant.html',fs.readFileSync('dist/index.html','utf8'));
