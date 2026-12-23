"""Short, bilingual speech. Cache the encoder only within one utterance."""
import numpy as np
from launch_intent import is_launch, maybe_launch
from pathlib import Path
from faster_whisper import WhisperModel
from faster_whisper.vad import get_speech_timestamps

class Commands(WhisperModel):
    frames=None
    encoded=None
    def encode(self,features):
        if self.frames is not None and np.array_equal(features,self.frames):
            return self.encoded
        self.encoded=super().encode(features)
        self.frames=features.copy()
        return self.encoded

    def decode(self,samples):
        try:
            features=self.feature_extractor(samples)
            frames=features.shape[-1]-1
            _,_,scores=self.detect_language(features=features[:,:frames])
            probs=dict(scores)
            lang='hi' if probs.get('hi',0)+probs.get('ur',0)>probs.get('en',0) else 'en'
            hint=('ट्रेडिंग जार्विस ओपन, जार्विस ट्रेडिंग खोलो, प्रॉफिट, पोजीशन, गूगल' if lang=='hi' else
                  'Open Jarvis Trading, Trading Jarvis open, dashboard, open positions, profit and loss, Google.')
            seg,_=self.transcribe(samples,language=lang,hotwords=hint,beam_size=4 if lang=='hi' else 2,temperature=0,
                condition_on_previous_text=False,without_timestamps=True,max_new_tokens=85,no_repeat_ngram_size=4)
            text=' '.join(s.text.strip() for s in seg if s.no_speech_prob<0.65 and s.avg_logprob>-1.1).strip()
            if len(samples)<=80000 and not is_launch(text) and maybe_launch(text):
                alt,_=self.transcribe(samples,language="en",beam_size=3,temperature=0,
                    hotwords="Trading Jarvis open, open dashboard, open trades",
                    without_timestamps=True,condition_on_previous_text=False,max_new_tokens=28)
                english=" ".join(s.text.strip() for s in alt if s.no_speech_prob<.5 and s.avg_logprob>-.9)
                if is_launch(english):return "Trading Jarvis open"
            return text
        finally:
            self.frames=self.encoded=None

def load():
    base=Path(__file__).resolve().parent/'.voice/base'
    if not (base/'model.bin').exists():
        base=next((Path.home()/'.cache/huggingface/hub/models--mobiuslabsgmbh--faster-whisper-large-v3-turbo/snapshots').glob('*/model.bin')).parent
    return Commands(str(base),device='cpu',compute_type='int8',cpu_threads=4,local_files_only=True)

def speech(samples):
    return get_speech_timestamps(samples,threshold=0.4,min_speech_duration_ms=140,
        min_silence_duration_ms=420,speech_pad_ms=100)

