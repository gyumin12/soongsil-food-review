import http from 'node:http';
import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {randomBytes, randomUUID, scrypt as scryptCallback, timingSafeEqual, createHash} from 'node:crypto';
import {promisify} from 'node:util';

const root=path.dirname(fileURLToPath(import.meta.url)),base=path.join(root,'dist');
const scrypt=promisify(scryptCallback),cookieName='hankki_session',sessionDuration=8*60*60*1000;
const hashOptions={N:32768,r:8,p:3,maxmem:64*1024*1024};
const types={'.html':'text/html; charset=utf-8','.css':'text/css; charset=utf-8','.js':'text/javascript; charset=utf-8','.svg':'image/svg+xml','.jpg':'image/jpeg','.ttf':'font/ttf','.txt':'text/plain; charset=utf-8','.json':'application/json; charset=utf-8'};
const seed=await fs.readFile(path.join(base,'restaurants.js'),'utf8');
const seedRestaurants=JSON.parse(seed.slice(seed.indexOf('=')+1).trim().replace(/;$/,''));
const validRestaurants=new Set(seedRestaurants.map(r=>r.id));
const restaurantCategories=new Set(['한식','일식','중식','양식','아시안','간편식']);
const allRestaurants=db=>db.users.flatMap(user=>user.restaurants||[]);
const hasRestaurant=(db,id)=>validRestaurants.has(id)||allRestaurants(db).some(r=>r.id===id);
const publicRestaurant=(restaurant,canEdit=false)=>{const {photo,...record}=restaurant;return {...record,canEdit,photoUrl:photo?`/api/restaurants/${restaurant.id}/photo`:null};};
class RequestError extends Error {constructor(status,message){super(message);this.status=status;}}
const publicUser=u=>({id:u.id,username:u.username,displayName:u.displayName});
const publicReview=(review,canDelete=false)=>({id:review.id,restaurantId:review.restaurantId,author:review.author,body:review.body,rating:review.rating,date:review.date,canDelete});
const tokenHash=value=>createHash('sha256').update(value).digest('hex');
const usernameKey=value=>typeof value==='string'?value.trim().toLowerCase():'';

function validateRestaurant(input){
  const clean=(key,max,min=0)=>{const value=typeof input[key]==='string'?input[key].trim():'';if(value.length<min||value.length>max)throw new RequestError(400,'식당 이름·주소·메뉴 등 입력한 내용을 확인해주세요.');return value;};
  const name=clean('name',60,2),address=clean('address',160,5),kind=clean('kind',80,1),menu=clean('menu',60,1),hours=clean('hours',160),description=clean('description',600);
  if(!restaurantCategories.has(input.category))throw new RequestError(400,'음식 종류를 선택해주세요.');
  const price=input.price==null?null:input.price;
  if(price!==null&&(!Number.isInteger(price)||price<0||price>1000000))throw new RequestError(400,'가격은 0~1,000,000원의 정수로 입력해주세요.');
  if(typeof input.lat!=='number'||typeof input.lng!=='number'||!Number.isFinite(input.lat)||!Number.isFinite(input.lng))throw new RequestError(400,'지도에서 식당 위치를 선택해주세요.');
  const mapX=(550+(input.lng-126.9568)*185000*Math.cos(37.49555*Math.PI/180))/11;
  const mapY=(335-(input.lat-37.49555)*185000)/6.7;
  if(mapX<0||mapX>100||mapY<0||mapY>100)throw new RequestError(400,'숭실대 주변 지도 영역 안에서 위치를 선택해주세요.');
  const image=['ramen','burger','pasta','salad'].includes(input.image)?input.image:'ramen';
  let photo=null;
  if(input.photoData){
    if(typeof input.photoData!=='string')throw new RequestError(400,'사진 파일을 확인해주세요.');
    const match=input.photoData.match(/^data:(image\/(?:jpeg|png|webp));base64,([A-Za-z0-9+/]+={0,2})$/);
    if(!match)throw new RequestError(400,'JPG·PNG·WebP 사진만 등록할 수 있어요.');
    const bytes=Buffer.from(match[2],'base64');
    const valid=match[1]==='image/jpeg'?bytes.subarray(0,3).equals(Buffer.from([255,216,255])):match[1]==='image/png'?bytes.subarray(0,8).equals(Buffer.from([137,80,78,71,13,10,26,10])):bytes.toString('ascii',0,4)==='RIFF'&&bytes.toString('ascii',8,12)==='WEBP';
    if(!valid||bytes.length<20||bytes.length>2*1024*1024)throw new RequestError(400,'올바른 2MB 이하의 사진을 선택해주세요.');
    photo={type:match[1],base64:match[2]};
  }
  if(input.removePhoto!==undefined&&typeof input.removePhoto!=='boolean')throw new RequestError(400,'사진 삭제 여부를 확인해주세요.');
  if(input.removePhoto&&photo)throw new RequestError(400,'사진 교체와 삭제는 함께 요청할 수 없어요.');
  return {name,category:input.category,kind,image,price,menus:[{name:menu,price}],hours:hours||null,description:description||'직접 등록한 식당이에요.',address,lat:input.lat,lng:input.lng,mapX:Math.round(mapX*1000)/1000,mapY:Math.round(mapY*1000)/1000,photo};
}
const normalizeRestaurant=value=>value.normalize('NFC').replace(/\s/g,'').toLowerCase();
const duplicatesRestaurant=(a,b)=>normalizeRestaurant(a.name)===normalizeRestaurant(b.name)&&normalizeRestaurant(a.address)===normalizeRestaurant(b.address);

export async function createHankkiServer({dataDir=process.env.HANKKI_DATA_DIR||path.join(root,'.data')}={}) {
  const databasePath=path.join(path.resolve(dataDir),'accounts.json');
  let database={version:1,users:[]};
  try {database=JSON.parse(await fs.readFile(databasePath,'utf8'));if(database.version!==1||!Array.isArray(database.users))throw new Error('Invalid account database');}
  catch(error){if(error.code!=='ENOENT')throw error;}
  // Preserve legacy records while making previously account-local map numbers unique.
  const usedNumbers=new Set(seedRestaurants.map(r=>r.number));
  let nextNumber=Math.max(seedRestaurants.length,...allRestaurants(database).map(r=>Number.isInteger(r.number)?r.number:0));
  for(const restaurant of allRestaurants(database)){
    if(!Number.isInteger(restaurant.number)||usedNumbers.has(restaurant.number))restaurant.number=++nextNumber;
    usedNumbers.add(restaurant.number);
  }
  const view=(user,db=database)=>({
    user:user?publicUser(user):null,
    favorites:user?[...user.favorites]:[],
    reviews:db.users.flatMap(owner=>(owner.reviews||[]).map(review=>publicReview(review,owner.id===user?.id))),
    restaurants:db.users.flatMap(owner=>(owner.restaurants||[]).map(restaurant=>publicRestaurant(restaurant,owner.id===user?.id)))
  });
  let writing=Promise.resolve();
  const sessions=new Map(),attempts=new Map(),dummySalt=randomBytes(16).toString('hex');
  const mutate=change=>{
    const operation=writing.then(async()=>{
      const next=structuredClone(database),result=change(next);
      await fs.mkdir(path.dirname(databasePath),{recursive:true,mode:0o700});
      const temp=databasePath+'.tmp';
      await fs.writeFile(temp,JSON.stringify(next,null,2),{encoding:'utf8',mode:0o600});
      await fs.rename(temp,databasePath);database=next;return result;
    });
    writing=operation.catch(()=>{});return operation;
  };
  function cookieToken(req){return (req.headers.cookie||'').split(';').map(s=>s.trim()).find(s=>s.startsWith(cookieName+'='))?.slice(cookieName.length+1)||'';}
  function currentUser(req){
    const session=sessions.get(tokenHash(cookieToken(req)));if(!session)return null;
    if(session.expiresAt<=Date.now()){sessions.delete(tokenHash(cookieToken(req)));return null;}
    return database.users.find(user=>user.id===session.userId)||null;
  }
  function requireUser(req){const user=currentUser(req);if(!user)throw new RequestError(401,'로그인 후 이용해주세요.');if(req.headers['x-hankki-account']!==user.id)throw new RequestError(409,'로그인 계정이 변경됐어요. 화면을 다시 불러와주세요.');return user;}
  function setSession(req,res,user){
    sessions.delete(tokenHash(cookieToken(req)));const token=randomBytes(32).toString('hex');
    sessions.set(tokenHash(token),{userId:user.id,expiresAt:Date.now()+sessionDuration});
    res.setHeader('Set-Cookie',`${cookieName}=${token}; Path=/; HttpOnly; SameSite=Strict; Max-Age=${sessionDuration/1000}`);
  }
  function limit(req,username){
    const now=Date.now();for(const [key,v] of attempts)if(v.reset<=now)attempts.delete(key);
    const key=`${req.socket.remoteAddress}:${username}`,v=attempts.get(key)||{count:0,reset:now+10*60*1000};
    if(v.count>=10)throw new RequestError(429,'로그인 시도가 많아요. 잠시 후 다시 시도해주세요.');v.count++;attempts.set(key,v);
  }
  async function body(req,maxBytes=16384){
    if(!String(req.headers['content-type']||'').toLowerCase().startsWith('application/json'))throw new RequestError(415,'JSON 형식으로 요청해주세요.');
    let raw='',bytes=0;for await(const chunk of req){bytes+=chunk.length;if(bytes>maxBytes)throw new RequestError(413,'입력한 내용이 너무 길어요.');raw+=chunk;}
    try {const result=JSON.parse(raw||'{}');if(!result||Array.isArray(result)||typeof result!=='object')throw Error();return result;}catch{throw new RequestError(400,'요청 형식을 확인해주세요.');}
  }
  function send(res,status,data){res.writeHead(status,{'Content-Type':'application/json; charset=utf-8','Cache-Control':'no-store'});res.end(JSON.stringify(data));}
  const server=http.createServer(async(req,res)=>{
    res.setHeader('X-Content-Type-Options','nosniff');res.setHeader('Referrer-Policy','same-origin');
    res.setHeader('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; font-src 'self'; connect-src 'self'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'");
    try {
      const host=req.headers.host||'';
      if(!/^(?:127\.0\.0\.1|localhost|\[::1\])(?::\d+)?$/i.test(host))throw new RequestError(403,'허용되지 않은 서버 주소입니다.');
      const url=new URL(req.url,`http://${host}`);let pathname;
      try {pathname=decodeURIComponent(url.pathname);}catch{throw new RequestError(400,'주소를 확인해주세요.');}
      if(pathname.startsWith('/api/')) {
        res.setHeader('Cache-Control','no-store');
        if(!['GET','POST','PUT','DELETE'].includes(req.method))throw new RequestError(405,'지원하지 않는 요청입니다.');
        if(req.method!=='GET'&&(req.headers['x-hankki-request']!=='1'||(req.headers.origin&&req.headers.origin!==`http://${host}`)))throw new RequestError(403,'페이지에서 다시 요청해주세요.');
        if(pathname==='/api/session'&&req.method==='GET'){send(res,200,view(currentUser(req)));return;}
        const photoMatch=pathname.match(/^\/api\/restaurants\/(custom-[a-f0-9-]{36})\/photo$/);
        if(photoMatch&&req.method==='GET'){
          const restaurant=allRestaurants(database).find(r=>r.id===photoMatch[1]);if(!restaurant?.photo)throw new RequestError(404,'사진을 찾을 수 없어요.');
          res.writeHead(200,{'Content-Type':restaurant.photo.type,'Cache-Control':'no-store','Cross-Origin-Resource-Policy':'same-origin'});res.end(Buffer.from(restaurant.photo.base64,'base64'));return;
        }
        if(pathname==='/api/restaurants'&&req.method==='POST'){
          const user=requireUser(req),input=await body(req,3*1024*1024);
          const values=validateRestaurant(input);
          const createdAt=new Date().toISOString();
          const result=await mutate(next=>{
            const owner=next.users.find(u=>u.id===user.id);owner.restaurants||=[];
            if(owner.restaurants.length>=50)throw new RequestError(400,'한 계정에 등록할 수 있는 식당은 최대 50곳이에요.');
            if(allRestaurants(next).some(r=>duplicatesRestaurant(r,values)))throw new RequestError(409,'같은 이름과 주소의 식당이 이미 있어요. 목록에서 확인해주세요.');
            const number=Math.max(seedRestaurants.length,...allRestaurants(next).map(r=>r.number))+1;
            const restaurant={...values,id:'custom-'+randomUUID(),number,custom:true,createdAt,checked:createdAt.slice(0,10),source:'sources.html#direct-registration',locationSource:'sources.html#direct-registration'};
            owner.restaurants.push(restaurant);return publicRestaurant(restaurant,true);
          });send(res,201,{restaurant:result});return;
        }
        const restaurantMatch=pathname.match(/^\/api\/restaurants\/([^/]+)$/);
        if(restaurantMatch&&['PUT','DELETE'].includes(req.method)){
          const user=requireUser(req),id=restaurantMatch[1];
          if(!(user.restaurants||[]).some(r=>r.id===id))throw new RequestError(404,'수정하거나 삭제할 수 있는 내 식당을 찾지 못했어요.');
          const input=req.method==='PUT'?await body(req,3*1024*1024):null;
          const values=input?validateRestaurant(input):null;
          const result=await mutate(next=>{
            const owner=next.users.find(u=>u.id===user.id),index=(owner.restaurants||[]).findIndex(r=>r.id===id);
            if(index<0)throw new RequestError(404,'이미 삭제된 식당이에요. 목록을 다시 확인해주세요.');
            if(req.method==='DELETE'){
              owner.restaurants.splice(index,1);
              for(const account of next.users){account.favorites=account.favorites.filter(value=>value!==id);account.reviews=account.reviews.filter(review=>review.restaurantId!==id);}
              return view(owner,next);
            }
            if(allRestaurants(next).some(r=>r.id!==id&&duplicatesRestaurant(r,values)))throw new RequestError(409,'같은 이름과 주소의 식당을 이미 등록했어요.');
            const previous=owner.restaurants[index],updatedAt=new Date().toISOString();
            const restaurant={...previous,...values,photo:input.removePhoto?null:(values.photo||previous.photo||null),updatedAt,checked:updatedAt.slice(0,10)};
            owner.restaurants[index]=restaurant;return {restaurant:publicRestaurant(restaurant,true)};
          });send(res,200,result);return;
        }
        if(pathname==='/api/register'&&req.method==='POST'){
          const input=await body(req),username=usernameKey(input.username),displayName=typeof input.displayName==='string'?input.displayName.trim():'',password=input.password;limit(req,username);
          if(!/^[a-z0-9._-]{3,24}$/.test(username))throw new RequestError(400,'아이디는 영문·숫자·._- 조합으로 3~24자 입력해주세요.');
          if(displayName.length<1||displayName.length>20)throw new RequestError(400,'닉네임은 1~20자로 입력해주세요.');
          if(typeof password!=='string'||password.length<8||password.length>128)throw new RequestError(400,'비밀번호는 8~128자로 입력해주세요.');
          if(database.users.some(u=>u.username===username))throw new RequestError(409,'이미 사용 중인 아이디예요.');
          const salt=randomBytes(16).toString('hex'),passwordHash=(await scrypt(password,salt,64,hashOptions)).toString('hex');
          const user=await mutate(next=>{if(next.users.some(u=>u.username===username))throw new RequestError(409,'이미 사용 중인 아이디예요.');const u={id:randomUUID(),username,displayName,salt,passwordHash,createdAt:new Date().toISOString(),favorites:[],reviews:[]};next.users.push(u);return u;});
          setSession(req,res,user);send(res,201,view(user));return;
        }
        if(pathname==='/api/login'&&req.method==='POST'){
          const input=await body(req),username=usernameKey(input.username);limit(req,username);
          if(typeof input.password!=='string'||input.password.length>128)throw new RequestError(400,'아이디와 비밀번호를 확인해주세요.');
          const user=database.users.find(u=>u.username===username),actual=await scrypt(input.password,user?.salt||dummySalt,64,hashOptions),expected=user?Buffer.from(user.passwordHash,'hex'):Buffer.alloc(64);
          if(!timingSafeEqual(actual,expected)||!user)throw new RequestError(401,'아이디 또는 비밀번호가 올바르지 않아요.');
          attempts.delete(`${req.socket.remoteAddress}:${username}`);setSession(req,res,user);send(res,200,view(user));return;
        }
        if(pathname==='/api/logout'&&req.method==='POST'){
          if(currentUser(req))requireUser(req);
          sessions.delete(tokenHash(cookieToken(req)));res.setHeader('Set-Cookie',`${cookieName}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0`);send(res,200,view(null));return;
        }
        if(pathname==='/api/favorites'&&req.method==='PUT'){
          const user=requireUser(req),input=await body(req);
          if(!Array.isArray(input.favorites)||input.favorites.length>validRestaurants.size+allRestaurants(database).length||input.favorites.some(id=>!hasRestaurant(database,id)))throw new RequestError(400,'즐겨찾기 식당 정보를 확인해주세요.');
          const result=await mutate(next=>{const owner=next.users.find(u=>u.id===user.id);if(input.favorites.some(id=>!hasRestaurant(next,id)))throw new RequestError(400,'삭제된 식당이 포함되어 있어요. 목록을 다시 확인해주세요.');owner.favorites=[...new Set(input.favorites)];return [...owner.favorites];});send(res,200,{favorites:result});return;
        }
        if(pathname==='/api/reviews'&&req.method==='POST'){
          const user=requireUser(req),input=await body(req);
          if(!hasRestaurant(database,input.restaurantId)||!Number.isInteger(input.rating)||input.rating<1||input.rating>5||typeof input.body!=='string'||input.body.trim().length<10||input.body.trim().length>1000)throw new RequestError(400,'식당, 평점, 10~1,000자의 리뷰를 확인해주세요.');
          const review={id:randomUUID(),restaurantId:input.restaurantId,author:user.displayName,body:input.body.trim(),rating:input.rating,date:new Date().toISOString()};
          await mutate(next=>{const owner=next.users.find(u=>u.id===user.id);if(!hasRestaurant(next,input.restaurantId))throw new RequestError(400,'삭제된 식당에는 리뷰를 남길 수 없어요.');owner.reviews.push(review);});send(res,201,{review:publicReview(review,true)});return;
        }
        const reviewMatch=pathname.match(/^\/api\/reviews\/([^/]+)$/);
        if(reviewMatch&&req.method==='DELETE'){
          const user=requireUser(req),id=reviewMatch[1];
          const result=await mutate(next=>{
            const owner=next.users.find(account=>account.id===user.id),index=owner.reviews.findIndex(review=>review.id===id);
            if(index<0)throw new RequestError(404,'삭제할 수 있는 내 리뷰를 찾지 못했어요.');
            owner.reviews.splice(index,1);return view(owner,next);
          });send(res,200,result);return;
        }
        throw new RequestError(404,'요청한 기능을 찾을 수 없어요.');
      }
      if(!['GET','HEAD'].includes(req.method))throw new RequestError(405,'지원하지 않는 요청입니다.');
      if(pathname.includes('\0')||pathname.split(/[\\/]/).some(part=>part.startsWith('.')))throw new RequestError(404,'Not found');
      const target=path.resolve(base,'.'+(pathname.endsWith('/')?pathname+'index.html':pathname));if(!target.startsWith(base+path.sep))throw new RequestError(403,'Not found');
      let data;try {data=await fs.readFile(target);}catch{throw new RequestError(404,'Not found');}
      res.writeHead(200,{'Content-Type':types[path.extname(target)]||'application/octet-stream','Cache-Control':'no-store'});res.end(req.method==='HEAD'?undefined:data);
    } catch(error){if(!res.headersSent)send(res,error.status||500,{error:error.status?error.message:'저장 중 문제가 생겼어요. 잠시 후 다시 시도해주세요.'});else res.end();}
  });
  const sweep=setInterval(()=>{for(const [id,s] of sessions)if(s.expiresAt<=Date.now())sessions.delete(id);},60000);sweep.unref();server.on('close',()=>clearInterval(sweep));return server;
}
