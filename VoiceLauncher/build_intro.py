"""Build the offline dashboard sting using the assistant's installed English voice."""
from pathlib import Path
import io, base64, re, subprocess
import wave
import numpy as np
from assistant import audio

rate = 44100
t = np.arange(int(3.74*rate))/rate
music = np.zeros((len(t),2))

def tone(start, duration, f, end, gain, attack, decay, pan=0):
    u=t-start
    x=np.clip(u/duration,0,1)
    env=np.minimum(1,x*duration/attack)*np.exp(-decay*x)*np.minimum(1,(1-x)*12)
    phase=2*np.pi*duration*(f*x+(end-f)*x*x/2)
    sound=gain*env*np.sin(phase)
    music[:] += sound[:,None]*np.sqrt([1-pan,1+pan])

# Field charge, lock chimes, and a sustained fifth behind the voice.
tone(0,.64,46,211,.155,.18,1.5)
tone(.08,.48,271,1080,.043,.29,1.6,-.45)
tone(.12,.47,274,1084,.04,.29,1.6,.45)
for i,f in enumerate([440,659.255,880,1318.51]):
    tone(.12+i*.097,.52,f,f,.044,.008,5,(-1)**i*.48)
tone(.46,.52,132,47,.19,.016,3)
for i,f in enumerate([110,164.814,220,329.628,441]):
    tone(.42,3.28,f,f+.18,.038/(1+i*.3),.15,1.7,(-1)**i*.32)
for i,f in enumerate([659.255,987.767,1318.51]):
    tone(3.01+i*.087,.53,f,f,.033,.01,4.3,(i-1)*.45)

def phrase(text):
    with wave.open(io.BytesIO(audio(text))) as f:
        v=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').astype(float)
        sr=f.getframerate()
    nz=np.flatnonzero(abs(v)>max(abs(v))*.007)
    v=v[max(0,nz[0]-500):nz[-1]+900]
    return np.interp(np.arange(0,len(v),sr/rate),np.arange(len(v)),v)/max(abs(v))

a,b=phrase("Welcome back, sir."),phrase("All systems online.")
speech=np.concatenate([a,np.zeros(int(.15*rate)),b])
if len(speech)>2.82*rate:
    speech=np.interp(np.linspace(0,len(speech)-1,int(2.82*rate)),np.arange(len(speech)),speech)
start=int(.60*rate)
voice=np.zeros_like(t)
voice[start:start+len(speech)]=np.tanh(1.75*speech)*.66
music[start:start+len(speech)]*=.61
music+=voice[:,None]
for delay,gain,ch in [(31,.075,0),(45,.065,1),(95,.038,0),(113,.033,1)]:
    music[:,ch]+=np.roll(voice,int(delay*rate/1000))*gain
music*=.78/np.max(np.abs(music))
with wave.open(str(Path(__file__).with_name("orbit.wav")),"wb") as f:
    f.setparams((2,2,rate,0,"NONE","not compressed"))
    f.writeframes((music*32767).astype("<i2").tobytes())
# Keep the browser version self-contained for the dashboard's static route.
root = Path(__file__).resolve().parent.parent
mp3 = subprocess.check_output(["ffmpeg","-loglevel","error","-i",str(root/"VoiceLauncher/orbit.wav"),
                               "-b:a","112k","-f","mp3","pipe:1"])
index = root/"web/index.html"
updated, count = re.subn(b'(<audio id="introSound"[^>]*base64,)[^"]+',
                         lambda m:m[1]+base64.b64encode(mp3),index.read_bytes())
assert count==1
index.write_bytes(updated)
print("Speech ends",round(.60+len(speech)/rate,2))
