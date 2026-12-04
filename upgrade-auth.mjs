import fs from 'node:fs';
let code=fs.readFileSync('dist/app.js','utf8');
const replace=(before,after)=>{if(!code.includes(before))throw new Error('Missing migration target: '+before.slice(0,70));code=code.replace(before,after);};
const start=code.indexOf('  const storageKeys ='),end=code.indexOf('  function toast(',start);
if(start<0||end<0)throw new Error('Storage section not found');
code=code.slice(0,start)+`  const auth=window.HankkiAuth;
  let user=null,favorites=[],reviews=[];
  function safeNext(value){try{const url=new URL(value||'favorites.html',location.href);const leaf=url.pathname.split('/').pop();if(url.origin!==location.origin||!['index.html','restaurants.html','map.html','detail.html','review.html','favorites.html','sources.html'].includes(leaf))return 'favorites.html';return leaf+url.search+url.hash;}catch{return 'favorites.html';}}
  function loginURL(next=file+location.search+location.hash){return 'auth.html?next='+encodeURIComponent(safeNext(next));}
  function accountHeader(){const node=$('#account-tools');if(!node)return;node.innerHTML=user?\`<span class="account-name" title="\${escape(user.username)}">\${escape(user.displayName)}님</span><button type="button" data-logout>로그아웃</button>\`:\`<a class="account-login" href="\${loginURL()}">로그인</a>\`;}
  function authPage(){currentNav('');window.renderHankkiAuth({auth,main,escape,mode:params.get('mode'),next:safeNext(params.get('next'))});}
  function loginGate(title,next){main.innerHTML=\`<div class="container page">\${breadcrumb([[title]])}\${empty('로그인하고 내 기록을 확인해요.','계정마다 리뷰와 즐겨찾기가 따로 저장돼요.','로그인하기',loginURL(next))}</div>\`;}
`+code.slice(end);
replace("const author=String(readStorage('ssu-hankki-nickname','')||'');", "if(!user){loginGate('리뷰 작성','review.html?id='+r.id);return;}const author=user.displayName;");
replace('<label for="nickname">닉네임 *</label><input id="nickname" name="nickname" autocomplete="nickname" required maxlength="20" value="${escape(author)}" placeholder="리뷰에 표시할 닉네임을 입력해주세요">','<label for="nickname">작성자 · 로그인한 계정</label><input id="nickname" name="nickname" readonly value="${escape(author)}" aria-readonly="true">');
const reviewStart=code.indexOf("form.addEventListener('submit',e=>",code.indexOf('  function reviewForm()'));
const reviewEnd=code.indexOf('\n  }',reviewStart);
if(reviewStart<0||reviewEnd<0)throw new Error('Review submit not found');
code=code.slice(0,reviewStart)+`form.addEventListener('submit',async e=>{e.preventDefault();const fd=new FormData(form),body=String(fd.get('body')||'').trim(),stars=Number(fd.get('rating')),err=$('#form-error');err.hidden=true;if(body.length<10||!Number.isInteger(stars)||stars<1||stars>5){err.textContent='평점과 10자 이상의 리뷰를 모두 입력해주세요.';err.hidden=false;return;}const button=form.querySelector('[type=submit]');button.disabled=true;try{await auth.addReview({restaurantId:r.id,body,rating:stars});location.href=detailURL(r)+'&review=created#reviews';}catch(error){if(error.status===401||error.status===409){await reloadAccount();return;}err.textContent=error.message;err.hidden=false;button.disabled=false;}});`+code.slice(reviewEnd);
replace("function favoritesPage() {currentNav('favorites');", "function favoritesPage() {currentNav('favorites');if(!user){document.title='즐겨찾기 · 숭실한끼';loginGate('즐겨찾기','favorites.html');return;}");
code=code.replaceAll('내 브라우저 리뷰','내 계정 리뷰').replaceAll('이 브라우저에서 직접 남긴 리뷰예요.','로그인한 계정에서 남긴 나의 리뷰예요.').replaceAll('리뷰와 즐겨찾기는 이 브라우저에 저장돼요. 다른 기기·사용자와 공유되지 않아요.','리뷰는 로그인한 계정에 저장돼요. 다른 계정에는 내 기록이 표시되지 않아요.').replaceAll('즐겨찾기는 이 브라우저에 저장돼요. 저장한 하트를 다시 누르면 목록에서 해제할 수 있어요.','즐겨찾기는 로그인한 계정에 저장돼요. 다른 계정으로 로그인해도 목록이 섞이지 않아요.');
replace('이 버전은 브라우저의 localStorage에 직접 작성한 리뷰와 즐겨찾기를 저장합니다. 리뷰와 별점은 외부 서비스에서 가져오거나 임의로 생성하지 않았습니다. 다른 사용자·기기와 공유되지 않으며 브라우저 데이터를 지우면 기록도 사라집니다. 공동 리뷰 서비스로 확장하려면 서버·데이터베이스·사용자 인증 연동이 필요합니다.','회원가입·로그인과 데이터 저장은 숭실한끼 로컬 서버에서 처리합니다. 계정별 ID로 리뷰와 즐겨찾기를 분리하며, 로그인한 계정의 기록만 불러옵니다. 로그아웃하면 서버 세션이 만료되고 화면의 개인 기록도 비워집니다. 예전 버전의 공용 브라우저 기록은 새 계정에 자동으로 가져오지 않습니다. 계정 데이터는 서버 폴더의 .data/accounts.json에 보관하며, 다른 기기에서 사용하려면 이 서버에 연결하는 별도의 호스팅 구성이 필요합니다.');
const eventsStart=code.indexOf("  document.addEventListener('click',e=>");
if(eventsStart<0)throw new Error('Events not found');
code=code.slice(0,eventsStart)+`  document.addEventListener('click',async e=>{
    const logout=e.target.closest('[data-logout]');
    if(logout){logout.disabled=true;try{await auth.logout();location.replace('auth.html');}catch(error){if(error.status===409){await reloadAccount();return;}toast(error.message);logout.disabled=false;}return;}
    const favorite=e.target.closest('[data-favorite]');
    if(favorite){const id=favorite.dataset.favorite;if(!validIds.has(id))return;if(!user){location.href=loginURL();return;}const saved=favorites.includes(id),next=saved?favorites.filter(x=>x!==id):[...favorites,id];favorite.disabled=true;try{favorites=await auth.updateFavorites(next);if(file==='favorites.html')favoritesPage();updateFavoriteUI();toast(saved?'즐겨찾기에서 해제했어요.':'내 계정의 한 끼 리스트에 저장했어요.');}catch(error){if(error.status===401||error.status===409){await reloadAccount();return;}toast(error.message);}finally{favorite.disabled=false;}}
    const pin=e.target.closest('[data-map-select]');if(pin)selectMap(pin.dataset.mapSelect);
  });
  const routes={'index.html':home,'restaurants.html':list,'detail.html':detail,'review.html':reviewForm,'favorites.html':favoritesPage,'map.html':mapPage,'sources.html':sources,'auth.html':authPage};
  function renderPage(){document.documentElement.classList.remove('session-refreshing');const state=auth.snapshot();user=state.user;favorites=state.favorites.filter(id=>validIds.has(id));reviews=state.reviews;accountHeader();(routes[file]||notFound)();updateFavoriteUI();if($('.map-canvas'))requestAnimationFrame(()=>centerMap(getRestaurant(params.get('id'))||restaurants[0]));}
  function showLoading(){user=null;favorites=[];reviews=[];accountHeader();main.innerHTML='<div class="container page"><p class="notice" role="status">계정 정보를 확인하고 있어요…</p></div>';}
  async function reloadAccount(){try{await auth.refresh();}catch(error){user=null;favorites=[];reviews=[];accountHeader();document.documentElement.classList.remove('session-refreshing');main.innerHTML=\`<div class="container page">\${empty('서버에 연결할 수 없어요.','실행하기.cmd로 숭실한끼 서버를 실행한 뒤 다시 접속해주세요.','다시 시도','index.html')}</div>\`;}}
  auth.on('loading',showLoading);auth.on('change',renderPage);void reloadAccount();
})();
`;
fs.writeFileSync('dist/app.js',code);
let template=fs.readFileSync('dist/index.html','utf8');
template=template.replace('<script defer src="app.js"></script>','<script defer src="auth.js"></script><script defer src="auth-view.js"></script><script defer src="app.js"></script>');
template=template.replace('<span class="campus-badge"><img src="assets/map-pin.svg" width="17" height="17" alt="">숭실대학교 주변</span>','<div class="account-tools" id="account-tools"><span class="meta">계정 확인 중…</span></div>');
for(const name of ['index','restaurants','detail','review','favorites','map','sources','auth'])fs.writeFileSync('dist/'+name+'.html',template);
