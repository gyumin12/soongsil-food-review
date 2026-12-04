import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import {once} from 'node:events';
import {randomUUID} from 'node:crypto';
import {createHankkiServer} from './auth-server.mjs';

const directory=await fs.mkdtemp(path.join(os.tmpdir(),'hankki-community-')),password='QA-'+randomUUID(),checks=[];
let server,origin;
async function start(){server=await createHankkiServer({dataDir:directory});server.listen(0,'127.0.0.1');await once(server,'listening');origin=`http://127.0.0.1:${server.address().port}`;}
async function close(){await new Promise((resolve,reject)=>server.close(error=>error?reject(error):resolve()));}
async function api(endpoint,{method='GET',body,user,expected=200,headers:extra={}}={}){
  const headers={Origin:origin,'X-Hankki-Request':'1',...extra};if(body!==undefined)headers['Content-Type']='application/json';if(user){headers.Cookie=user.cookie;headers['X-Hankki-Account']=user.data.user.id;}
  Object.assign(headers,extra);
  const response=await fetch(origin+endpoint,{method,headers,body:body===undefined?undefined:JSON.stringify(body)}),data=await response.json();assert.equal(response.status,expected,JSON.stringify(data));return {data,cookie:response.headers.get('set-cookie')?.split(';')[0]};
}
const register=username=>api('/api/register',{method:'POST',body:{username,displayName:username==='community_a'?'작성자 A':'작성자 B',password},expected:201});
const payload={name:'공유 검증 식당',category:'한식',address:'서울특별시 동작구 상도로61길 23',kind:'비빔밥',menu:'비빔밥',price:9000,image:'salad',lat:37.495058,lng:126.956241};
const average=reviews=>reviews.reduce((sum,r)=>sum+r.rating,0)/reviews.length;
await start();
try{
  let a=await register('community_a'),b=await register('community_b');
  const image=await fs.readFile('dist/assets/salad.jpg');
  const restaurant=(await api('/api/restaurants',{method:'POST',user:a,body:{...payload,photoData:'data:image/jpeg;base64,'+image.toString('base64')},expected:201})).data.restaurant;
  const second=(await api('/api/restaurants',{method:'POST',user:b,body:{...payload,name:'다른 공유 식당'},expected:201})).data.restaurant;
  assert.notEqual(second.number,restaurant.number);
  const reviewA=(await api('/api/reviews',{method:'POST',user:a,body:{restaurantId:restaurant.id,rating:5,body:'작성자 A가 남긴 모두에게 공개되는 리뷰입니다.',author:'위조 작성자',userId:b.data.user.id},expected:201})).data.review;
  const reviewB=(await api('/api/reviews',{method:'POST',user:b,body:{restaurantId:restaurant.id,rating:3,body:'작성자 B가 같은 식당에 남긴 공개 리뷰입니다.'},expected:201})).data.review;
  await api('/api/favorites',{method:'PUT',user:a,body:{favorites:[restaurant.id,'goreng']}});
  await api('/api/favorites',{method:'PUT',user:b,body:{favorites:[restaurant.id]}});
  let guest=(await api('/api/session')).data;
  assert.equal(guest.user,null);assert.deepEqual(guest.favorites,[]);assert.equal(guest.reviews.length,2);assert.equal(average(guest.reviews),4);assert.equal(guest.restaurants.length,2);assert(guest.reviews.every(r=>!r.canDelete));assert(guest.restaurants.every(r=>!r.canEdit));assert.equal(guest.reviews.find(r=>r.id===reviewA.id).author,'작성자 A');
  const json=JSON.stringify(guest);for(const forbidden of ['passwordHash','salt','username',a.data.user.id,b.data.user.id,'base64'])assert(!json.includes(forbidden));
  const photo=await fetch(origin+restaurant.photoUrl);assert.equal(photo.status,200);assert.deepEqual(Buffer.from(await photo.arrayBuffer()),image);
  const bView=(await api('/api/session',{user:b})).data;assert.equal(bView.reviews.find(r=>r.id===reviewA.id).canDelete,false);assert.equal(bView.reviews.find(r=>r.id===reviewB.id).canDelete,true);assert.deepEqual(bView.favorites,[restaurant.id]);
  checks.push('Guests and other accounts see all restaurant details/photos/reviews; aggregate ratings use both accounts; private favorites and credentials remain private.');
  const deletion='/api/reviews/'+reviewA.id;
  await api(deletion,{method:'DELETE',expected:401});await api(deletion,{method:'DELETE',user:b,expected:404});
  await api('/api/reviews/'+reviewB.id,{method:'DELETE',user:a,expected:404});
  await api(deletion,{method:'DELETE',user:a,headers:{Origin:'http://example.com'},expected:403});
  await api(deletion,{method:'DELETE',user:a,headers:{'X-Hankki-Account':b.data.user.id},expected:409});
  await api('/api/reviews',{method:'POST',body:{restaurantId:restaurant.id,rating:5,body:'로그인하지 않은 상태에서는 작성할 수 없는 리뷰입니다.'},expected:401});
  const deleted=(await api(deletion,{method:'DELETE',user:a})).data;
  assert.deepEqual(deleted.reviews.map(r=>r.id),[reviewB.id]);assert.equal(average(deleted.reviews),3);assert.deepEqual(deleted.favorites,[restaurant.id,'goreng']);assert.equal(deleted.restaurants.length,2);
  await api(deletion,{method:'DELETE',user:a,expected:404});
  checks.push('Only the review author can delete; guests, other authors, restaurant owners, stale account headers and cross-origin requests cannot delete someone else’s review. Deletion updates public review counts/average.');
  const loggedOut=(await api('/api/logout',{method:'POST',user:b,body:{}})).data;assert.equal(loggedOut.user,null);assert.equal(loggedOut.reviews.length,1);assert.equal(loggedOut.restaurants.length,2);assert.deepEqual(loggedOut.favorites,[]);
  await close();
  // Existing account-local records have no public/permission flags and may reuse map numbers.
  const dbPath=path.join(directory,'accounts.json'),legacy=JSON.parse(await fs.readFile(dbPath,'utf8'));legacy.users[1].restaurants[0].number=legacy.users[0].restaurants[0].number;await fs.writeFile(dbPath,JSON.stringify(legacy));
  await start();guest=(await api('/api/session')).data;assert.equal(guest.reviews.length,1);assert(!guest.reviews.some(r=>r.id===reviewA.id));assert.equal(new Set(guest.restaurants.map(r=>r.number)).size,2);
  a=await api('/api/login',{method:'POST',body:{username:'community_a',password}});b=await api('/api/login',{method:'POST',body:{username:'community_b',password}});
  assert.deepEqual(a.data.favorites,[restaurant.id,'goreng']);assert.equal(b.data.reviews[0].canDelete,true);
  await api('/api/restaurants/'+restaurant.id,{method:'DELETE',user:a});
  guest=(await api('/api/session')).data;assert.equal(guest.reviews.length,0);assert.equal(guest.restaurants.length,1);assert.equal(guest.restaurants[0].id,second.id);assert.deepEqual((await api('/api/session',{user:b})).data.favorites,[]);assert.deepEqual((await api('/api/session',{user:a})).data.favorites,['goreng']);assert.equal((await fetch(origin+restaurant.photoUrl)).status,404);
  await close();await start();guest=(await api('/api/session')).data;assert.equal(guest.reviews.length,0);assert.equal(guest.restaurants.length,1);
  checks.push('Legacy account records are public without re-registration; duplicate map numbers repaired; logout/restart preserve public content and separate favorites; restaurant deletion cleans references across all accounts.');
  const result={passed:true,checks};await fs.writeFile('community-test-results.json',JSON.stringify(result,null,2));console.log(JSON.stringify(result));
}finally{await close();}
