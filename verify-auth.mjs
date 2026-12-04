import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import {once} from 'node:events';
import {randomUUID} from 'node:crypto';
import {createHankkiServer} from './auth-server.mjs';
const temp=await fs.mkdtemp(path.join(os.tmpdir(),'hankki-auth-test-'));
let server=await createHankkiServer({dataDir:temp});server.listen(0,'127.0.0.1');await once(server,'listening');
let origin=`http://127.0.0.1:${server.address().port}`;
const password='Test-'+randomUUID(),checks=[];
async function request(endpoint,{method='GET',body,cookie,account,expected=200,extraHeaders={}}={}){
  const headers={'X-Hankki-Request':'1',Origin:origin,...extraHeaders};if(body!==undefined)headers['Content-Type']='application/json';if(cookie)headers.Cookie=cookie;if(account)headers['X-Hankki-Account']=account;
  const response=await fetch(origin+endpoint,{method,headers,body:body===undefined?undefined:JSON.stringify(body)}),data=await response.json();assert.equal(response.status,expected,`${endpoint}: ${JSON.stringify(data)}`);return {data,cookie:response.headers.get('set-cookie')?.split(';')[0],headers:response.headers};
}
async function close(){await new Promise((resolve,reject)=>server.close(error=>error?reject(error):resolve()));}
try{
  const guest=await request('/api/session');assert.equal(guest.data.user,null);assert.deepEqual(guest.data.favorites,[]);assert.deepEqual(guest.data.reviews,[]);
  await request('/api/favorites',{method:'PUT',body:{favorites:['pasta']},expected:401});
  const a=await request('/api/register',{method:'POST',body:{username:'tester_a',displayName:'테스터A',password},expected:201});
  assert.match(a.headers.get('set-cookie'),/HttpOnly/);assert.match(a.headers.get('set-cookie'),/SameSite=Strict/);assert(!JSON.stringify(a.data).includes('passwordHash'));assert(!JSON.stringify(a.data).includes('salt'));
  const aid=a.data.user.id;
  await request('/api/favorites',{method:'PUT',cookie:a.cookie,account:aid,body:{favorites:['pasta','goreng']}});
  await request('/api/reviews',{method:'POST',cookie:a.cookie,account:aid,body:{restaurantId:'pasta',rating:5,body:'계정 A에서 작성한 테스트용 리뷰입니다.',author:'다른 사람',userId:'tamper'},expected:201});
  assert.equal((await request('/api/session',{cookie:a.cookie})).data.reviews[0].author,'테스터A');
  await request('/api/logout',{method:'POST',cookie:a.cookie,account:aid,body:{}});
  const old=await request('/api/session',{cookie:a.cookie});assert.equal(old.data.user,null);assert.equal(old.data.reviews.length,1);assert.equal(old.data.reviews[0].canDelete,false);
  await request('/api/favorites',{method:'PUT',cookie:a.cookie,account:aid,body:{favorites:[]},expected:401});
  checks.push('Guest private writes blocked; logout invalidates old session.');
  const b=await request('/api/register',{method:'POST',body:{username:'tester_b',displayName:'테스터B',password},expected:201}),bid=b.data.user.id;
  assert.deepEqual(b.data.favorites,[]);assert.equal(b.data.reviews.length,1);assert.equal(b.data.reviews[0].canDelete,false);
  await request('/api/favorites',{method:'PUT',cookie:b.cookie,account:bid,body:{favorites:['subway'],userId:aid}});
  await request('/api/favorites',{method:'PUT',cookie:b.cookie,account:aid,body:{favorites:['ginza']},expected:409});
  await request('/api/logout',{method:'POST',cookie:b.cookie,account:aid,body:{},expected:409});
  const bAfter=await request('/api/session',{cookie:b.cookie});assert.deepEqual(bAfter.data.favorites,['subway']);assert.equal(bAfter.data.reviews.length,1);
  checks.push('B favorites start empty while reviews are public; spoofed user IDs and stale account requests cannot change another account.');
  await request('/api/login',{method:'POST',body:{username:'tester_a',password:'wrong-password'},expected:401});
  await request('/api/register',{method:'POST',body:{username:'TESTER_A',displayName:'중복',password},expected:409});
  const aAgain=await request('/api/login',{method:'POST',body:{username:'TESTER_A',password}});
  assert.equal(aAgain.data.user.id,aid);assert.deepEqual(aAgain.data.favorites,['pasta','goreng']);assert.equal(aAgain.data.reviews.length,1);
  checks.push('Wrong password and duplicate IDs rejected; A login restores private favorites and own review permissions.');
  await request('/api/favorites',{method:'PUT',cookie:aAgain.cookie,account:aid,body:{favorites:['invalid-restaurant']},expected:400});
  await request('/api/reviews',{method:'POST',cookie:aAgain.cookie,account:aid,body:{restaurantId:'pasta',rating:7,body:'유효하지 않은 평점 테스트입니다.'},expected:400});
  await request('/api/favorites',{method:'PUT',cookie:aAgain.cookie,account:aid,body:{favorites:[]},extraHeaders:{Origin:'https://example.com'},expected:403});
  for(const url of ['/.data/accounts.json','/auth-server.mjs','/api/users'])assert.equal((await fetch(origin+url)).status,404);
  const db=JSON.parse(await fs.readFile(path.join(temp,'accounts.json'),'utf8'));assert(!JSON.stringify(db).includes(password));assert.notEqual(db.users[0].salt,db.users[1].salt);assert.notEqual(db.users[0].passwordHash,db.users[1].passwordHash);
  checks.push('Input validation, cross-origin protection, private data paths, distinct salted hashes verified.');
  await close();server=await createHankkiServer({dataDir:temp});server.listen(0,'127.0.0.1');await once(server,'listening');origin=`http://127.0.0.1:${server.address().port}`;
  const aRestart=await request('/api/login',{method:'POST',body:{username:'tester_a',password}});assert.deepEqual(aRestart.data.favorites,['pasta','goreng']);assert.equal(aRestart.data.reviews.length,1);
  const bRestart=await request('/api/login',{method:'POST',body:{username:'tester_b',password}});assert.deepEqual(bRestart.data.favorites,['subway']);assert.equal(bRestart.data.reviews.length,1);assert.equal(bRestart.data.reviews[0].canDelete,false);
  checks.push('Server restart preserves shared reviews and separate favorites; sessions require reauthentication.');
  await fs.writeFile('auth-test-results.json',JSON.stringify({passed:true,checks},null,2));console.log(JSON.stringify({passed:true,checks}));
}finally{await close();}
