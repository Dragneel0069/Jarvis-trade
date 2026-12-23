import os,sys,json,re,time,subprocess,urllib.request,urllib.parse,datetime,io,wave,winsound,ctypes,webbrowser,traceback
from pathlib import Path
import online
from launch_intent import is_launch, maybe_launch
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
DESK="http://127.0.0.1:8790"
os.environ.update(HF_HUB_OFFLINE="1",OMP_NUM_THREADS="3",OPENBLAS_NUM_THREADS="1")
voices={}
recognizer=None

def local(url, body=None, timeout=5):
    req=urllib.request.Request(url,data=None if body is None else json.dumps(body).encode(),headers={"Content-Type":"application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=timeout) as r:
        return json.load(r)

def listen():
    import threading
    global recognizer
    def prepare():
        global recognizer
        import quick
        if recognizer is None:
            recognizer=quick.load()
    warm=threading.Thread(target=prepare) if recognizer is None else None
    if warm:warm.start()
    winsound.PlaySound(str(HERE/'ready.wav'),winsound.SND_FILENAME)
    import numpy as np,sounddevice as sd
    import quick
    buf=[]
    talking=False
    with sd.RawInputStream(samplerate=16000,channels=1,dtype='int16',blocksize=1600) as mic:
        print("Listening",flush=True)
        for i in range(150):
            block=np.frombuffer(bytes(mic.read(1600)[0]),dtype=np.int16).astype('float32')/32768
            buf.append(block)
            if len(buf)%2:continue
            # Detect the end of speech independently of constant fan noise.
            recent=np.concatenate(buf[-28:])
            spans=quick.speech(recent)
            if spans:talking=True
            if talking and (not spans or len(recent)-spans[-1]['end']>=9600):break
            if not talking and i>=74:break
    if warm:warm.join()
    if not talking:return ''
    print("Thinking",flush=True)
    return transcribe(np.concatenate(buf))

def transcribe(samples):
    global recognizer
    import quick
    spans=quick.speech(samples)
    if not spans:return ''
    if recognizer is None:recognizer=quick.load()
    started=time.monotonic()
    text=recognizer.decode(samples[max(0,spans[0]['start']-1600):])
    record_route('speech %.2fs' % (time.monotonic()-started))
    return text

def audio(text):
    from piper_tts import PiperVoice
    name='hi_IN-rohan-medium' if re.search('[\u0900-\u097f]',text) else 'en_US-lessac-medium'
    if name not in voices:voices[name]=PiperVoice.load(str(HERE/(name+'.onnx')))
    out=io.BytesIO()
    with wave.open(out,'wb') as w:
        voices[name].synthesize_wav(re.sub(r'[*#_]', '', text)[:650],w)
    return out.getvalue()

def speak(text):
    if text:
        sound=audio(text)
        print("Speaking",flush=True)
        winsound.PlaySound(sound,winsound.SND_MEMORY)

def start():
    record_route("dashboard.launch")
    subprocess.Popen([os.environ['COMSPEC'],'/d','/c','Start.bat'],cwd=ROOT,creationflags=subprocess.CREATE_NO_WINDOW)

def market(q):
    compact=re.sub(r'[^a-z]','',q)
    for ticker,alias in {'BTCUSD':'bitcoin|बिटकॉइन|बिट कॉइन|बीटीसी','ETHUSD':'ethereum|ईथर|एथेरियम','SOLUSD':'solana|सोलाना','XAUUSD':'gold|गोल्ड|सोना','XAGUSD':'silver|सिल्वर|चांदी','EURUSD':'euro dollar|यूरो डॉलर','GBPUSD':'pound dollar','USDJPY':'dollar yen','USDCHF':'dollar franc','USDCAD':'dollar canada','AUDUSD':'aussie','NZDUSD':'kiwi'}.items():
        if ticker.lower() in compact or re.search(alias,q): return ticker
    return ''


def desk():
    d=local(DESK+'/api/desk')
    if not d.get('key') or d.get('brokerOffline') or d.get('age',999)>30:raise ValueError('Offline')
    return d

def report(q,say):
    d=desk()
    positions=d['positions']
    account=d['kind'].upper()
    if re.search('ready|रेडी|सेटअप|setup',q):
        ready=[r['name']+' '+m['name'] for r in d['rows'] if str(r['feed']).lower()=='live' for m in r['models'] if m['stage']=='READY']
        return account+' '+say(f'{len(ready)} ready setups. ',f'{len(ready)} सेटअप तैयार हैं। ')+', '.join(ready[:4])
    if re.search('profit|प्रॉफिट|loss|नुकसान|मुनाफ|pnl|p and l|p & l|p&l|लॉस|पी एन एल',q):
        trades=local(DESK+'/api/trades?key='+d['key'])
        day=datetime.date.today()
        if desk()['key']!=d['key']:raise ValueError('Account changed')
        net=sum(t['pnl'] for t in trades if t.get('closed') and t.get('pnl') is not None and datetime.date.fromtimestamp(t['closed'])==day)
        floating=sum(p['profit'] for p in positions)
        return account+' '+say(f"Today's journal closed trades, {net:.2f} dollars. Floating P and L, {floating:.2f} dollars.",f'आज बंद ट्रेड का नतीजा {net:.2f} डॉलर। खुली पोजीशन का नतीजा {floating:.2f} डॉलर।')
    details=', '.join(f"{p['symbol']} {'buy' if p['type']==0 else 'sell'} {p['volume']} lots, {p['profit']:.2f} dollars" for p in positions[:5])
    if len(positions)>5:details=say('First five. ','पहली पाँच। ')+details
    return account+' '+str(len(positions))+say(' open positions. ',' खुली पोजीशन। ')+('Armed' if d['armed'] else 'Auto off')+'. '+details

def record_route(event):
    # Keep action names only, never transcripts or model replies.
    try:
        log=HERE/'actions.log'
        with log.open('w' if log.exists() and log.stat().st_size>65536 else 'a') as f:
            f.write(datetime.datetime.now().isoformat(timespec='seconds')+' '+event+'\n')
    except OSError:
        pass

def route(question):
    q=question.casefold().strip(' .?!।,')
    q=re.sub(r'प्र[ूोॉ]फि?ट','प्रॉफिट',q)
    hi=bool(re.search(r'[\u0900-\u097f]|\b(karo|kholo|dikhao|batao|hai|kya|kitna|aaj|bajao)\b',q))
    def say(en,hindi):return hindi if hi else en
    def has(pattern):return re.search(pattern,q) is not None
    if is_launch(q):
        start()
        return ''  # The dashboard launcher supplies the spoken greeting.
    request=online.parse(q)
    if request:
        kind,term=request
        if kind=='ignore':return say('No action taken.','ठीक है।')
        if kind=='google':
            record_route('search.google')
            online.chrome_tab('https://www.google.com/search?q='+urllib.parse.quote_plus(term))
            return say('Opening Google search.','गूगल पर खोज रहा हूँ।')
        if kind=='home':
            online.chrome_tab('https://music.youtube.com/')
            return say('Opening YouTube Music.','यूट्यूब म्यूजिक खोल रहा हूँ।')
        if kind=='stop':
            if not online.active or online.invoke('stop')=='review':
                return say('Please pause the Chrome tab.','क्रोम टैब में पॉज़ करें।')
            record_route('music.stop')
            return say('Stopped.','बंद कर दिया।')
        if kind=='music':
            result,_=online.play(kind,term)
            record_route('music.'+result)
            return '' if result=='opened' else say('Please check Chrome.','क्रोम चेक करें।')
    if has(r'\b(close|exit|buy|sell|place|modify|cancel)\b|खरीद|बेच|बंद|क्लोज'):
        return say('Voice trading is disabled.','आवाज से ट्रेड नहीं कर सकता।')
    if has(r'\b(ready|setups?|profit|loss|pnl|p and l|p & l|p&l|open trades?|positions?|trading status|jarvis status)\b|रेडी|सेटअप|प्रॉफिट|लॉस|नुकसान|मुनाफ|पी एन एल|ओपन ट्रेड|खुले ट्रेड|कितने ट्रेड|पोजीशन|पोजिशन|ट्रेडिंग स्टेटस'):
        record_route('dashboard.report')
        try:return report(q,say)
        except (ValueError,OSError,KeyError,TypeError):
            return say('Live data unavailable. Check Trading Jarvis.','लाइव डेटा उपलब्ध नहीं है।')
    sym=market(q)
    if sym and has('show|chart|open|दिखा|खोल|चार्ट|dikha|kholo'):
        try:local(DESK+'/health')
        except OSError:start()
        for _ in range(15):
            try:local(DESK+'/health');break
            except OSError:time.sleep(1)
        webbrowser.open(DESK+'/#chart='+sym)
        return say('Opening '+sym+' chart.',sym+' का चार्ट खोल रहा हूँ।')
    record_route('command.unclear')
    return say('Please repeat. Say open dashboard, profit and loss, play song plus a title, or Google search.','कमांड फिर से बोलें। जार्विस खोलने के लिए ओपन डैशबोर्ड बोलें।')

if __name__=='__main__':
    for line in sys.stdin:
        try:
            winsound.PlaySound(None,0)
            if line.strip()=='listen':
                question=listen()
                if question:speak(route(question))
                else:winsound.PlaySound(str(HERE/'retry.wav'),winsound.SND_FILENAME)
            elif line.strip()=='launch':
                start()
                # The launcher plays the greeting once.
            else:speak(route(line.strip()))
            print("media:on" if online.active else "media:off",flush=True)
            print('done',flush=True)
        except Exception as exc:
            print("media:on" if online.active else "media:off",flush=True)
            record_route("worker.error")
            (HERE/'error.log').write_text(datetime.datetime.now().isoformat()+' '+type(exc).__name__+' '+str(traceback.extract_tb(exc.__traceback__)[-1].lineno))
            try:speak('I could not complete that. Please try again.')
            except Exception:pass
            print('error',flush=True)

