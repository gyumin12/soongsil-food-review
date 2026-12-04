import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import {once} from 'node:events';
import {randomUUID} from 'node:crypto';
import {createHankkiServer} from './auth-server.mjs';

const directory=await fs.mkdtemp(path.join(os.tmpdir(),'hankki-management-'));
let server,origin;
const checks=[],password='QA-'+randomUUID();
async function start(){server=await createHankkiServer({dataDir:directory});server.listen(0,'127.0.0.1');await once(server,'listening');origin=`http://127.0.0.1:${server.address().port}`;}
async function close(){await new Promise((resolve,reject)=>server.close(error=>error?reject(error):resolve()));}
async function api(endpoint,{method='GET',body,user,expected=200,headers:extra={}}={}){
  const headers={Origin:origin,'X-Hankki-Request':'1',...extra};
  if(body!==undefined)headers['Content-Type']='application/json';
  if(user){headers.Cookie=user.cookie;headers['X-Hankki-Account']=user.data.user.id;}
  const response=await fetch(origin+endpoint,{method,headers,body:body===undefined?undefined:JSON.stringify(body)});
  const data=await response.json();assert.equal(response.status,expected,JSON.stringify(data));
  return {data,cookie:response.headers.get('set-cookie')?.split(';')[0]};
}
const payload={name:'관리 검증 식당',category:'양식',address:'서울특별시 동작구 상도로61길 23',kind:'파스타',menu:'파스타',price:9000,hours:'11:00–20:00',description:'수정과 삭제 기능을 검증하는 테스트 식당입니다.',image:'pasta',lat:37.495058,lng:126.956241};
const register=username=>api('/api/register',{method:'POST',body:{username,displayName:username,password},expected:201});
const photo=async(url,user,expected=200)=>{const response=await fetch(origin+url,{headers:{Cookie:user.cookie}});assert.equal(response.status,expected);return Buffer.from(await response.arrayBuffer());};
await start();
try{
  const a=await register('manage_a'),b=await register('manage_b');
  const originalImage=await fs.readFile('dist/assets/ramen.jpg'),replacement=await fs.readFile('dist/assets/pasta.jpg');
  const photoData='data:image/jpeg;base64,'+originalImage.toString('base64');
  const original=(await api('/api/restaurants',{method:'POST',user:a,body:{...payload,photoData},expected:201})).data.restaurant;
  const endpoint='/api/restaurants/'+original.id;
  const other=(await api('/api/restaurants',{method:'POST',user:a,body:{...payload,name:'유지할 식당'},expected:201})).data.restaurant;
  const bOwn=(await api('/api/restaurants',{method:'POST',user:b,body:{...payload,name:'B의 별도 식당'},expected:201})).data.restaurant;
  for(const method of ['PUT','DELETE']){
    await api(endpoint,{method,body:method==='PUT'?payload:undefined,expected:401});
    await api(endpoint,{method,user:b,body:method==='PUT'?payload:undefined,expected:404});
    await api('/api/restaurants/goreng',{method,user:a,body:method==='PUT'?payload:undefined,expected:404});
    await api(endpoint,{method,user:a,body:method==='PUT'?payload:undefined,headers:{Origin:'http://untrusted.example'},expected:403});
  }
  checks.push('Only the owner can edit/delete; anonymous, other-account, seed and cross-origin requests are rejected.');
  await api('/api/favorites',{method:'PUT',user:a,body:{favorites:[original.id,other.id,'goreng']}});
  for(const id of [original.id,other.id,'goreng'])await api('/api/reviews',{method:'POST',user:a,body:{restaurantId:id,rating:4,body:'삭제 범위를 검증하기 위해 작성한 테스트 리뷰입니다.'},expected:201});
  const updatedPayload={...payload,name:'수정된 검증 식당',menu:'크림 파스타',kind:'크림 파스타',price:11000,description:'새 소개입니다.',lat:37.4955,lng:126.9565};
  const edited=(await api(endpoint,{method:'PUT',user:a,body:updatedPayload})).data.restaurant;
  for(const key of ['id','number','createdAt'])assert.equal(edited[key],original[key]);
  for(const key of ['name','price','description','lat','lng'])assert.equal(edited[key],updatedPayload[key]);
  assert.equal(edited.menus[0].name,'크림 파스타');assert(edited.updatedAt);assert.notEqual(edited.mapX,original.mapX);assert(!('photo' in edited));
  assert.deepEqual(await photo(edited.photoUrl,a),originalImage);
  let snapshot=(await api('/api/session',{user:a})).data;assert.equal(snapshot.reviews.length,3);assert(snapshot.favorites.includes(original.id));
  await api(endpoint,{method:'PUT',user:a,body:{...updatedPayload,price:-1},expected:400});
  await api(endpoint,{method:'PUT',user:a,body:{...updatedPayload,lat:38},expected:400});
  await api(endpoint,{method:'PUT',user:a,body:{...updatedPayload,name:other.name},expected:409});
  assert.equal((await api('/api/session',{user:a})).data.restaurants[0].name,updatedPayload.name);
  checks.push('Edits preserve ID/number/creation date/photo/reviews/favorites; menu, price and map update; invalid/duplicate edits do not corrupt data.');
  const replaced=(await api(endpoint,{method:'PUT',user:a,body:{...updatedPayload,photoData:'data:image/jpeg;base64,'+replacement.toString('base64')}})).data.restaurant;
  assert.deepEqual(await photo(replaced.photoUrl,a),replacement);
  await api(endpoint,{method:'PUT',user:a,body:{...updatedPayload,removePhoto:true,photoData},expected:400});
  const removed=(await api(endpoint,{method:'PUT',user:a,body:{...updatedPayload,removePhoto:true,image:'burger'}})).data.restaurant;
  assert.equal(removed.photoUrl,null);assert.equal(removed.image,'burger');await photo(original.photoUrl,a,404);
  await api(endpoint,{method:'PUT',user:a,body:{...updatedPayload,photoData}});
  checks.push('Photo retention, replacement and explicit removal work independently; removed images are inaccessible.');
  await close();await start();
  let restored=await api('/api/login',{method:'POST',body:{username:'manage_a',password}});
  assert.equal(restored.data.restaurants[0].name,updatedPayload.name);assert.deepEqual(await photo(original.photoUrl,restored),originalImage);
  const deleted=(await api(endpoint,{method:'DELETE',user:restored})).data;
  assert.deepEqual(deleted.restaurants.map(r=>r.id),[other.id,bOwn.id]);assert.deepEqual(deleted.favorites,[other.id,'goreng']);assert.equal(deleted.reviews.length,2);assert(deleted.reviews.every(r=>r.restaurantId!==original.id));
  await photo(original.photoUrl,restored,404);
  await api(endpoint,{method:'DELETE',user:restored,expected:404});
  await api(endpoint,{method:'PUT',user:restored,body:payload,expected:404});
  const newRestaurant=(await api('/api/restaurants',{method:'POST',user:restored,body:payload,expected:201})).data.restaurant;
  assert(newRestaurant.number>other.number);assert.notEqual(newRestaurant.id,original.id);
  const bLogin=await api('/api/login',{method:'POST',body:{username:'manage_b',password}});assert.equal(bLogin.data.restaurants.find(r=>r.canEdit).id,bOwn.id);
  checks.push('Deletion removes only the selected restaurant and its associated photo/reviews/favorites; other records/accounts remain intact; new map numbers stay unique.');
  await close();await start();restored=await api('/api/login',{method:'POST',body:{username:'manage_a',password}});
  assert(!restored.data.restaurants.some(r=>r.id===original.id));assert.equal(restored.data.restaurants.length,3);assert.equal(restored.data.reviews.length,2);
  const db=JSON.parse(await fs.readFile(path.join(directory,'accounts.json'),'utf8'));assert(!db.users[0].restaurants.some(r=>r.id===original.id));
  checks.push('Edits and deletions persist across server restarts with no orphaned records.');
  const result={passed:true,checks};await fs.writeFile('management-test-results.json',JSON.stringify(result,null,2));console.log(JSON.stringify(result));
}finally{await close();}
