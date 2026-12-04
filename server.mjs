import {createHankkiServer} from './auth-server.mjs';
const server=await createHankkiServer();
const port=Number(process.env.PORT||4173);
server.on('error',error=>{console.error(error.code==='EADDRINUSE'?`포트 ${port}가 사용 중입니다. 이전 실행 창을 닫고 다시 실행해주세요.`:'서버를 시작하지 못했습니다.');process.exitCode=1;});
server.listen(port,'127.0.0.1',()=>console.log(`Local: http://127.0.0.1:${port}`));
