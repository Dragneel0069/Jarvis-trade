"""Interactive voice setup. Never automatically enroll background audio."""
import tkinter as tk
import threading,queue,time
from pathlib import Path
import numpy as np
import sounddevice as sd
import speaker

root=tk.Tk()
root.title('Jarvis  |  Voice setup')
root.configure(bg='#101b29')
root.resizable(False,False)
root.attributes('-topmost',True)
root.after(1400,lambda:root.attributes('-topmost',False))
def label(s,size,color):
    widget=tk.Label(root,text=s,bg='#101b29',fg=color,font=('Segoe UI',size),wraplength=470,justify='center')
    widget.pack(padx=26,pady=9)
    return widget
label('J A R V I S    /    V O I C E   I D',11,'#65dfc1')
title=label('Teach Jarvis your voice',21,'#f0f6ff')
info=label('Find a quiet place and pause music. Read the phrase shown each time you see LISTENING. Five samples and one final check. Only your encrypted voice profile is saved on this PC.',11,'#bfd2e6')
progress=label('○   ○   ○   ○   ○   ○',17,'#65dfc1')
messages=queue.Queue()
samples=[]
def record():
    import quick,wake
    try:
        model=quick.load()
        while len(samples)<6:
            extended=len(samples) in (3,4)
            phrase='Hey Jarvis stop music' if extended else 'Hey Jarvis'
            messages.put(('Next sample','Get ready for “'+phrase+'”'))
            time.sleep(1.1)
            messages.put(('LISTENING','Say “'+phrase+'” now'))
            audio=sd.rec(48000,samplerate=16000,channels=1,dtype='float32',blocking=True).flatten()
            messages.put(('Checking…','Keep the room quiet.'))
            if wake.verify(model,audio)!=('stop' if extended else 'wake'):
                messages.put(('retry','Say “'+phrase+'” clearly, once.'))
                return
            vec=speaker.embedding(audio)
            if samples and float(vec@speaker.unit(np.mean(samples,axis=0)))<.55:
                messages.put(('retry','Voice differed from earlier samples. Try the same distance from the mic.'))
                return
            if len(samples)==5:
                if not speaker.matches(vec,np.asarray(samples)):
                    messages.put(('retry','Final check did not match. Please try again.'))
                    return
                speaker.save(samples)
            samples.append(vec)
        messages.put(('done','Voice ID is ready. Close this window and try “Hey Jarvis”.'))
    except Exception as exc:
        messages.put(('retry','Check your microphone and try again. '+type(exc).__name__))
def start():
    button.configure(state='disabled')
    title.configure(text='Preparing microphone…')
    info.configure(text='Wait for LISTENING before speaking.')
    threading.Thread(target=record,daemon=True).start()
def refresh():
    while not messages.empty():
        status,detail=messages.get()
        progress.configure(text='   '.join(['●']*len(samples)+['○']*(6-len(samples))))
        info.configure(text=detail)
        if status=='done':
            title.configure(text='Voice verified')
            button.configure(text='Close',command=root.destroy,state='normal')
        elif status=='retry':
            title.configure(text='Try sample '+str(len(samples)+1)+' again')
            button.configure(text='Retry',state='normal')
        else:title.configure(text=status)
    root.after(50,refresh)
button=tk.Button(root,text='Start',font=('Segoe UI',13,'bold'),bg='#65dfc1',fg='#08221e',width=18,command=start)
button.pack(pady=22)
if speaker.PROFILE.exists():messages.put(('done','A profile already exists. No changes made.'))
refresh()
root.mainloop()
