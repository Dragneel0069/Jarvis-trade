"""Offline fallback for Hey Jarvis. Microphone frames stay in RAM."""
import sys,threading,time,os,re
from collections import deque
os.environ["OPENBLAS_NUM_THREADS"]="1"
import numpy as np
from openwakeword.model import Model

def build():
    return Model(wakeword_models=['hey_jarvis_v0.1.onnx'],inference_framework='onnx',
        melspec_model_path='melspectrogram.onnx',embedding_model_path='embedding_model.onnx',ncpu=1)

def verify(recognizer, samples):
    # No prompt or hotwords here. Require the spoken prefix, even for high scores.
    segments,_=recognizer.transcribe(samples,language="en",temperature=0,beam_size=1,
        condition_on_previous_text=False,without_timestamps=True,max_new_tokens=25)
    words=" ".join(re.findall("[a-z]+"," ".join(s.text for s in segments
        if s.no_speech_prob<.6 and s.avg_logprob>-1.1).lower()))
    if words=="hey jarvis":return "wake"
    if words.startswith("hey jarvis "):
        tail=words[11:]
        if tail in ("stop music","stop the music","pause music","stop","top music"):return "stop"
        from launch_intent import is_launch
        if is_launch(tail):return "launch"
        return "wake"
    return None

def verified_action(recognizer,samples):
    import speaker
    if not speaker.owner(samples):return None
    return verify(recognizer,samples)

def verified_stop(payload):
    import base64,io,wave,speaker
    from scipy.signal import resample_poly
    try:
        with wave.open(io.BytesIO(base64.b64decode(payload,validate=True))) as f:
            if f.getsampwidth()!=2 or f.getnframes()>6*f.getframerate():return False
            pcm=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2')
            audio=pcm.reshape(-1,f.getnchannels()).mean(axis=1)/32768
            return speaker.owner(resample_poly(audio,16000,f.getframerate()))
    except Exception:
        return False

def run():
    import sounddevice as sd
    done=threading.Event()
    active=threading.Event()
    active.set()
    def commands():
        for line in sys.stdin:
            if line.startswith("stopcheck "):
                if active.is_set() and verified_stop(line.strip()[10:]) and active.is_set():
                    active.clear()
                    print("stop",flush=True)
            elif line.strip()=='resume': active.set()
            else: active.clear()
        done.set()
        active.set()
    threading.Thread(target=commands,daemon=True).start()
    import quick
    model=build()
    recognizer=quick.load()
    while not done.is_set():
        active.wait()
        if done.is_set():break
        try:
            model.reset()
            frames=deque(maxlen=24)
            hits=0
            with sd.RawInputStream(samplerate=16000,channels=1,dtype='int16',blocksize=1280) as stream:
                print('ready',flush=True)
                while active.is_set() and not done.is_set():
                    raw=np.frombuffer(bytes(stream.read(1280)[0]),dtype=np.int16)
                    gain=min(5.0,20000/max(1,float(np.max(np.abs(raw.astype('float32'))))))
                    score=max(model.predict((raw*gain).astype('int16')).values())
                    frames.append(raw)
                    hits=hits+1 if score>=0.70 else 0
                    if hits>=2 and active.is_set():
                        samples=list(frames)
                        # Allow a one-breath dashboard command to finish after the wake word.
                        for n in range(25):
                            if not active.is_set():break
                            samples.append(np.frombuffer(bytes(stream.read(1280)[0]),dtype=np.int16))
                            if n>=8 and all(np.max(np.abs(f.astype("float32")))<550 for f in samples[-4:]):break
                        if not active.is_set():break
                        action=verified_action(recognizer,np.concatenate(samples).astype("float32")/32768)
                        if action and active.is_set():
                            active.clear()
                            print(action,flush=True)
                        else:
                            print("ignored",flush=True)
                        break
        except Exception as e:
            print(type(e).__name__,flush=True)
            done.wait(5)
if __name__=='__main__':run()

