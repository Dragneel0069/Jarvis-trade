"""Local speaker gate. Only the DPAPI-protected embeddings persist."""
import os, hashlib
from pathlib import Path
import numpy as np
import win32crypt
import sherpa_onnx as sherpa

MODEL=Path(__file__).resolve().parent/'.voice/speaker.onnx'
PROFILE=Path(os.environ['LOCALAPPDATA'])/'TradingJarvis'/'voice.dpapi'
THRESHOLD=.55
engine=None

def unit(x):
    norm=np.linalg.norm(x)
    if not np.isfinite(norm) or norm<1e-7:raise ValueError('Invalid sample')
    return x/norm

def embedding(audio):
    global engine
    x=np.asarray(audio,dtype=np.float32).ravel()
    voiced=np.flatnonzero(np.abs(x)>max(.004,np.max(np.abs(x))*.07))
    if len(voiced)<650 or voiced[-1]-voiced[0]<4800:raise ValueError('Too quiet or short')
    x=x[max(0,voiced[0]-2400):voiced[-1]+2400]
    if engine is None:
        if hashlib.sha256(MODEL.read_bytes()).hexdigest()!='98daf9bcf1c8abf3db374fec4c27a5eda7c58705bb3f180d057b085a72a88bb5':
            raise ValueError('Model integrity check failed')
        engine=sherpa.SpeakerEmbeddingExtractor(sherpa.SpeakerEmbeddingExtractorConfig(model=str(MODEL),num_threads=2))
    stream=engine.create_stream()
    stream.accept_waveform(16000,x)
    stream.input_finished()
    if not engine.is_ready(stream):raise ValueError('Need more speech')
    return unit(np.asarray(engine.compute(stream),dtype=np.float32))

def matches(v,refs):
    return float(v @ unit(refs.mean(axis=0)))>=THRESHOLD and np.count_nonzero(refs@v>=.43)>=3

def save(refs):
    arr=np.asarray(refs,dtype='<f4')
    if arr.shape!=(5,512) or not all(matches(v,np.delete(arr,i,axis=0)) for i,v in enumerate(arr)):
        raise ValueError('Inconsistent samples')
    PROFILE.parent.mkdir(parents=True,exist_ok=True)
    blob=win32crypt.CryptProtectData(arr.tobytes(),'Jarvis voice',None,None,None,1)
    with PROFILE.open('xb') as f:f.write(blob)

def owner(audio):
    try:
        raw=win32crypt.CryptUnprotectData(PROFILE.read_bytes(),None,None,None,1)[1]
        return matches(embedding(audio),np.frombuffer(raw,dtype='<f4').reshape(5,512))
    except Exception:
        return False
