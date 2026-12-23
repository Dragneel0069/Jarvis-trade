"""Explicit online voice actions. Only send a title or search query."""
import re, os, subprocess, json, webbrowser, unicodedata
from pathlib import Path
from urllib.parse import quote_plus
HERE=Path(__file__).resolve().parent
current_title=''
active=False

def parse(text):
    s=unicodedata.normalize('NFKC',text.casefold()).replace('़','').strip(' ,.!?।')
    s=re.sub(r'^(?:(?:hey )?jarvis|जार्विस)[, ]+','',s)
    s=re.sub(r'^(?:(?:can|could|would) you |please |प्लीज |कृपया |मेरे लिए |मेरे लिये |मुझे |mere liye |mujhe )+','',s)
    s=re.sub(r'(?:,? please| प्लीज)$','',s)
    if re.search(r"\b(?:never|not|don't|dont|mat|nahi)\b|मत |नहीं",s):
        return 'ignore',''
    if re.fullmatch(r'(?:stop|pause|स्टॉप|रोक)(?: the)?(?: music| song| youtube music| म्यूजिक| गाना)?|(?:youtube music|music|song|गाना|म्यूजिक) (?:band kar do|band karo|roko|बंद करो|बंद कर दो|रोक दो|बन्द करो)',s):
        return 'stop',''
    if s in ('open youtube music','यूट्यूब म्यूजिक खोलो'):return 'home',''
    search=re.fullmatch(r'(?:google(?: search)?|search(?: on google)?|गूगल(?: पर| पे)?(?: सर्च)?|सर्च)(?: for| करो| कर दो| pe search karo| par search karo)?[ ,:]+(.+)',s)
    if search:
        term=re.sub(r'(?: सर्च करो| सर्च कर दो| search karo)$','',search[1]).strip()
        if term and term not in ('search','सर्च','करो'):return 'google',term
    # Never send a guessed dashboard request to a music service.
    if re.search(r'jarv|jerv|trad|training|dashboard|open|position|profit|loss|जार|ट्रेड|ट्रेनिंग|ओपन|खोल|पोजीशन|प्रॉफिट',s):
        return None
    title=None
    for pattern in (
        r'(?:play|प्ले) (?:the )?(?:song|gaana|गाना|सॉन्ग) (.+)',
        r'(?:play|प्ले) (.+?) (?:on youtube music|यूट्यूब म्यूजिक पर)',
        r'(?:youtube music|यूट्यूब म्यूजिक)[, ]+(?:play|प्ले) (.+)',
        r'(?:गाना|gaana|song) (.+?) (?:चलाओ|बजाओ|बजा दो|चला दो|bajao|chalao)',
        r'(.+?) (?:गाना|gaana|song) (?:चलाओ|बजाओ|बजा दो|चला दो|bajao|chalao)'):
        match=re.fullmatch(pattern,s)
        if match:
            title=match[1].strip()
            break
    if title and title not in ('music','song','some music','any','random','anything','youtube music','गाना'):
        return 'music',title[:180]
    return None

def chrome_tab(url):
    for folder in ("ProgramFiles", "LOCALAPPDATA", "ProgramFiles(x86)"):
        exe=Path(os.environ.get(folder,""))/"Google/Chrome/Application/chrome.exe"
        if exe.is_file():
            subprocess.Popen([str(exe),"--new-tab",url])
            return
    webbrowser.open_new_tab(url)

async def session_for(title):
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    manager=await Manager.request_async()
    if not title:return None
    for session in manager.get_sessions():
        if 'chrome' not in session.source_app_user_model_id.lower():continue
        props=await session.try_get_media_properties_async()
        if props and props.title.strip().casefold()==title.strip().casefold():
            return session
    return None

async def pause_track(title):
    session=await session_for(title)
    return bool(session and await session.try_pause_async())

def invoke(kind):
    global active,current_title
    import asyncio
    if not active:return 'stopped'
    try:
        if not asyncio.run(pause_track(current_title)):return 'review'
    except Exception:return 'review'
    active=False
    current_title=''
    return 'stopped'

def play(kind,query):
    global active,current_title
    from ytmusicapi import YTMusic
    import requests
    class Session(requests.Session):
        def request(self,*args,**kwargs):
            kwargs['timeout']=8
            return super().request(*args,**kwargs)
    vid=None
    name=query
    if kind=='music':
        try:
            with Session() as session:
                hits=YTMusic(requests_session=session).search(query,filter='songs',limit=5)
            hit=next(h for h in hits if re.fullmatch('[A-Za-z0-9_-]{11}',h.get('videoId') or ''))
            vid=hit['videoId']
            name=hit['title'][:80]
        except Exception:pass
    if active:invoke('stop')
    base='https://music.youtube.com'
    url=base+('/watch?v='+vid if vid else '/search?q='+quote_plus(query))
    chrome_tab(url)
    active=bool(vid)
    current_title=name if vid else ''
    return ('opened' if vid else 'review'),name
