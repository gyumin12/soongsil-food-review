import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import {once} from 'node:events';
import {randomUUID} from 'node:crypto';
import {createHankkiServer} from './auth-server.mjs';
const directory=await fs.mkdtemp(path.join(os.tmpdir(),'hankki-restaurants-'));
let server=await createHankkiServer({dataDir:directory});server.listen(0,'127.0.0.1');await once(server,'listening');
let origin=`http://127.0.0.1:${server.address().port}`;
const password='Only-For-QA-'+randomUUID(),checks=[];
async function api(endpoint,{method='GET',body,cookie,account,expected=200}={}){
  const headers={Origin:origin,'X-Hankki-Request':'1'};if(body!==undefined)headers['Content-Type']='application/json';if(cookie)headers.Cookie=cookie;if(account)headers['X-Hankki-Account']=account;
  const response=await fetch(origin+endpoint,{method,headers,body:body===undefined?undefined:JSON.stringify(body)}),data=await response.json();assert.equal(response.status,expected,JSON.stringify(data));return {data,cookie:response.headers.get('set-cookie')?.split(';')[0]};
}
const accountOptions=user=>({cookie:user.cookie,account:user.data.user.id});
const payload={name:'검증 식당',category:'한식',address:'서울특별시 동작구 상도로61길 23',kind:'제육덮밥',menu:'제육덮밥',price:8500,hours:'11:00–20:00',description:'식당 직접 등록 기능을 확인하는 테스트입니다.',image:'salad',lat:37.495058,lng:126.956241};
async function close(){await new Promise((resolve,reject)=>server.close(error=>error?reject(error):resolve()));}
try{
  await api('/api/restaurants',{method:'POST',body:payload,expected:401});
  const a=await api('/api/register',{method:'POST',body:{username:'restaurant_a',displayName:'테스터A',password},expected:201});
  await api('/api/restaurants',{method:'POST',...accountOptions(a),body:{...payload,lat:null},expected:400});
  await api('/api/restaurants',{method:'POST',...accountOptions(a),body:{...payload,lat:37.57},expected:400});
  await api('/api/restaurants',{method:'POST',...accountOptions(a),body:{...payload,price:-1},expected:400});
  await api('/api/restaurants',{method:'POST',...accountOptions(a),body:{...payload,category:'invalid'},expected:400});
  await api('/api/restaurants',{method:'POST',...accountOptions(a),body:{...payload,photoData:'data:image/svg+xml;base64,PHN2Zz48L3N2Zz4='},expected:400});
  checks.push('Anonymous registration, invalid category/price/location/image rejected.');
  const image=await fs.readFile('dist/assets/ramen.jpg');
  const saved=await api('/api/restaurants',{method:'POST',...accountOptions(a),body:{...payload,userId:'another-account',photoData:'data:image/jpeg;base64,'+image.toString('base64')},expected:201});
  const restaurant=saved.data.restaurant;
  assert(restaurant.id.startsWith('custom-'));assert.equal(restaurant.number,13);assert.equal(restaurant.custom,true);assert(!('photo'in restaurant));assert(restaurant.photoUrl);
  assert(Math.abs(restaurant.mapX-42.541)<.01);assert(Math.abs(restaurant.mapY-63.585)<.01);
  await api('/api/restaurants',{method:'POST',...accountOptions(a),body:payload,expected:409});
  await api('/api/favorites',{method:'PUT',...accountOptions(a),body:{favorites:[restaurant.id]}});
  await api('/api/reviews',{method:'POST',...accountOptions(a),body:{restaurantId:restaurant.id,rating:4,body:'직접 등록한 식당에 남기는 기능 확인용 리뷰입니다.'},expected:201});
  const own=(await api('/api/session',{cookie:a.cookie})).data;assert.equal(own.restaurants.length,1);assert.deepEqual(own.favorites,[restaurant.id]);assert.equal(own.reviews[0].restaurantId,restaurant.id);
  const photo=await fetch(origin+restaurant.photoUrl,{headers:{Cookie:a.cookie}});assert.equal(photo.status,200);assert.equal(photo.headers.get('cache-control'),'no-store');assert.equal(Buffer.from(await photo.arrayBuffer()).length,image.length);
  checks.push('Restaurant, coordinates and photo persist; own custom restaurant supports favorites/reviews.');
  const b=await api('/api/register',{method:'POST',body:{username:'restaurant_b',displayName:'테스터B',password},expected:201});
  assert.equal(b.data.restaurants[0].id,restaurant.id);assert.equal(b.data.restaurants[0].canEdit,false);
  await api('/api/favorites',{method:'PUT',...accountOptions(b),body:{favorites:[restaurant.id]}});
  await api('/api/reviews',{method:'POST',...accountOptions(b),body:{restaurantId:restaurant.id,rating:4,body:'다른 계정에서 공개 식당에 남기는 테스트 리뷰입니다.'},expected:201});
  assert.equal((await fetch(origin+restaurant.photoUrl,{headers:{Cookie:b.cookie}})).status,200);
  assert.equal((await fetch(origin+restaurant.photoUrl)).status,200);
  await api('/api/restaurants',{method:'POST',...accountOptions(b),body:payload,expected:409});
  const bOwn=await api('/api/restaurants',{method:'POST',...accountOptions(b),body:{...payload,name:'B의 식당'},expected:201});assert.notEqual(bOwn.data.restaurant.id,restaurant.id);assert.notEqual(bOwn.data.restaurant.number,restaurant.number);
  checks.push('Guest and B see public restaurant/photos; B can review/favorite it; duplicate shared listings are rejected and map numbers stay unique.');
  await close();server=await createHankkiServer({dataDir:directory});server.listen(0,'127.0.0.1');await once(server,'listening');origin=`http://127.0.0.1:${server.address().port}`;
  const restored=await api('/api/login',{method:'POST',body:{username:'restaurant_a',password}});assert.equal(restored.data.restaurants[0].id,restaurant.id);assert.equal(restored.data.reviews.length,2);assert.deepEqual(restored.data.favorites,[restaurant.id]);
  const withoutPrice=await api('/api/restaurants',{method:'POST',...accountOptions(restored),body:{...payload,name:'가격 없는 식당',price:null},expected:201});assert.equal(withoutPrice.data.restaurant.price,null);assert.equal(withoutPrice.data.restaurant.photoUrl,null);
  checks.push('Restart/relogin restores restaurant, image and related records; optional price/photo work.');
  await fs.writeFile('restaurant-test-results.json',JSON.stringify({passed:true,checks},null,2));console.log(JSON.stringify({passed:true,checks}));
}finally{await close();}
