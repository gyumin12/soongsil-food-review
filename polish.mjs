import fs from 'node:fs';
const path='dist/app.js';
let code=fs.readFileSync(path,'utf8');
code=code.replace('function selectMap(id) {','function centerMap(r) {const viewport=$(".map-viewport"),canvas=$(".map-canvas");if(viewport&&canvas&&viewport.scrollWidth>viewport.clientWidth){const [x]=pinPoint(r);viewport.scrollTo({left:canvas.clientWidth*x/100-viewport.clientWidth/2,behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth"});}}\n  function selectMap(id) {');
code=code.replace("if(file==='map.html'){const url=new URL(location.href);", "centerMap(r);if(file==='map.html'){const url=new URL(location.href);");
code=code.replace('assets/campus-map.svg" download="숭실대_주변_지도.svg"','assets/soongsil-food-map.svg" download="숭실대_식당12곳_지도.svg"');
code=code.replace('(routes[file]||notFound)();updateFavoriteUI();', '(routes[file]||notFound)();updateFavoriteUI();if($(".map-canvas"))requestAnimationFrame(()=>centerMap(getRestaurant(params.get("id"))||restaurants[0]));');
fs.writeFileSync(path,code);
