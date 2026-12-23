// Private to this assistant process. Accept only validated YouTube video IDs.
const pw=require('./.voice/node_modules/playwright-core');
const readline=require('readline');
let browser,page;
const check=process.argv.includes('--check');
async function command({kind,id,query}) {
  if(kind==='stop'){
    if(browser)await browser.close().catch(()=>{});
    browser=page=null;
    return 'stopped';
  }
  if(!['music','video'].includes(kind))return 'failed';
  if(!browser?.isConnected()){
    browser=await pw.chromium.launch({channel:'chrome',headless:false,args:check?['--mute-audio']:[]});
    page=null;
  }
  if(!page||page.isClosed())page=await browser.newPage({viewport:null});
  const music=kind==='music';
  const base=music?'https://music.youtube.com':'https://www.youtube.com';
  await page.bringToFront();
  if(id&&!/^[a-zA-Z0-9_-]{11}$/.test(id))return 'failed';
  const url=base+(id?'/watch?v='+id:(music?'/search?q=':'/results?search_query=')+encodeURIComponent(query));
  await page.goto(url,{waitUntil:'domcontentloaded',timeout:18000});
  if(!id && !music){
    const first=page.locator('ytd-video-renderer a#video-title[href^="/watch"]').first();
    await first.click({timeout:7000});
  }
  const video=page.locator('video').first();
  await video.waitFor({state:'attached',timeout:11000});
  await video.evaluate(v=>{ if(v.paused) v.play().catch(()=>{}); });
  await page.waitForFunction(()=>Array.from(document.querySelectorAll('video')).some(v=>!v.paused && v.currentTime>0.25),null,{timeout:1700}).catch(()=>{});
  if(await video.evaluate(v=>v.paused)){
    const play=page.locator(music?'ytmusic-player-bar #play-pause-button[title^="Play"]':'.ytp-play-button[title^="Play"]').first();
    if(await play.isVisible() && await video.evaluate(v=>v.paused))await play.click({timeout:2000});
  }
  await page.waitForFunction(()=>Array.from(document.querySelectorAll('video')).some(v=>!v.paused && v.currentTime>0.25 && !v.ended),null,{timeout:12000});
  return 'playing';
}
(async()=>{
  for await(const line of readline.createInterface({input:process.stdin})){
    try{console.log(await command(JSON.parse(line)))}
    catch(e){
      if(check && page && !page.isClosed())console.error(e.message.slice(0,100),await page.locator('video').evaluateAll(v=>v.map(x=>[x.paused,x.currentTime,x.readyState,x.error?.message])),(await page.locator('body').innerText()).slice(0,320));
      console.log(page&&!page.isClosed()?'review':'failed')}
  }
  if(browser)await browser.close().catch(()=>{});
})()
