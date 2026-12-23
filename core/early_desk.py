"""Local, same-origin, one-shot request mailbox. Never calls MT5.
The automatic executor is the only writer of orders and the only authority on
whether an offer is still valid. The scanner only publishes previews and queues
an opaque offer ID; a browser cannot supply prices, volume, symbol or direction.
"""
import json
import logging
import os
import re
import secrets
import tempfile
import time
from pathlib import Path
from local_files import replace_file

TTL = 12
EXECUTOR_VERSION = '4.4.0'
from strategy_alignment import (ALIGNMENT_POLICY, CONFIRMED_MODELS, COUNTERTREND_REVIEW,
                                SPREAD_REVIEW, alignment, evaluation_stage)


def manual_candidate(row, m):
    """Manual-only confirmed setup, not a general override of REVIEW."""
    n = CONFIRMED_MODELS.get(m.get('model'))
    a = alignment(row, m)
    return bool(n and a['signal_d'] and isinstance(m.get('checks'), list) and len(m['checks']) == n
                and not a['aligned'] and evaluation_stage(row, m))
MODELS = {'five': (5, 6), 'course4h': (4, 5), 'flip': (5, 6)}
STATE_FILE = 'EARLY_DESK_STATE.json'
PREFIXES = {
    'five': ('5m CHoCH confirmed','Separate 5m BOS confirmed','BOS impulse-extreme candle mapped','Origin OB retested','1m sweep with reclaim confirmed'),
    'course4h': ('4H direction and origin zone mapped','4H zone touched by 15m price','15m market shift after HTF touch','15m sweep after market shift'),
    'flip': ('15m direction and origin POI mapped','First sweep at 15m POI','Intervening reaction pivot (flip proxy)','Second sweep of first extreme','Aligned 5m market shift after second sweep'),
}
HEX = re.compile(r'^[0-9a-f]{24}$')


def atomic(path, value):
    tmp = None
    try:
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            json.dump(value, f, allow_nan=False, separators=(',', ':'))
            f.flush(); os.fsync(f.fileno())
        replace_file(tmp, path)
    finally:
        if tmp is not None and tmp.exists(): tmp.unlink()


def read_json(path):
    try:
        with open(path, encoding='utf-8') as f:
            raw = f.read(1024*1024+1)
        if len(raw)>1024*1024: return None
        obj=json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except (OSError, ValueError, UnicodeError): return None


def match_candidate(state, offer):
    row=(state.get('symbols') or {}).get(offer.get('symbol')) or {}
    if state.get('version') not in ('3.1.9','3.2.0'): return None
    if row.get('live') is not True or row.get('feed_state')!='LIVE': return None
    if not all(type(row.get(k)) in (int,float) and 0<=row[k]<=15 for k in ('quote_age_observed','analysis_age')):return None
    found=[m for m in (row.get('summary') or {}).get('models',[]) if
           m.get('model')==offer.get('model') and m.get('key')==offer.get('key') and m.get('d')==offer.get('d')]
    if len(found)!=1: return None
    m=found[0]; spec=MODELS.get(m.get('model')); checks=m.get('checks')
    if offer.get('kind') == 'manual-confirmed':
        return m if manual_candidate(row,m) and m.get('signal_t') == offer.get('signal_t') else None
    if offer.get('kind','early') != 'early': return None
    if (not spec or m.get('stage')!='FORMING' or type(m.get('d')) is not int or m['d'] not in (-1,1)
            or not isinstance(checks,list) or tuple(checks)!=PREFIXES[m['model']]
            or not isinstance(m.get('early'),dict) or m['early'].get('reason')): return None
    return m


def desk_state(folder,state,now=None):
    now=time.time() if now is None else now
    if state.get('version') not in ('3.1.9','3.2.0'): return None,'One-click requires scanner 3.1.9 or 3.2.0.'
    c=state.get('connection') or {}
    real=state.get('jarvis_real_bound') is True and c.get('account_type')=='real'
    if (not real and (c.get('account_type')!='demo' or c.get('server')!='Elefin-Demo')) or c.get('verified') is not True or c.get('connected') is not True:
        return None,'DEMO ONLY — verified Elefin demo required.'
    if not (type(state.get('worker_age')) in (int,float) and 0<=state['worker_age']<=15 and type(state.get('server_time')) in (int,float) and abs(now-state['server_time'])<=15):
        return None,'Scanner snapshot is stale. Wait for synchronized data.'
    x=read_json(folder/STATE_FILE)
    if not x or x.get('version')!=EXECUTOR_VERSION or x.get('account')!=[c.get('login'),c.get('server'),2 if real else 0] or x.get('source_id')!=c.get('source_id'):
        return None,'Start the updated START_AUTO_DEMO.bat on this demo account.'
    beat=x.get('heartbeat')
    if not isinstance(beat,(int,float)) or not 0<=now-beat<=TTL or not HEX.fullmatch(str(x.get('session',''))):
        return None,'Executor offline or heartbeat stale. No early order can be queued.'
    return x,''


def public(folder,state):
    x,reason=desk_state(folder,state)
    if x is None:return dict(available=False,status=reason,offers=[],blocked=[],feedback=None)
    offers=[o for o in x.get('offers',[]) if o.get('expires',0)>=time.time() and match_candidate(state,o)] if x.get('accepting') else []
    return dict(available=bool(x.get('accepting')),status=x.get('status','WAIT'),offers=offers,
                blocked=x.get('blocked',[]),feedback=x.get('feedback'),alignment_policy=ALIGNMENT_POLICY,management=x.get('management'))


def queue(folder,state,payload,now=None):
    now=time.time() if now is None else now
    if not isinstance(payload,dict) or set(payload)!= {'offer_id'} or not isinstance(payload['offer_id'],str) or not HEX.fullmatch(payload['offer_id']):
        raise ValueError('Only an opaque current offer ID is accepted.')
    x,reason=desk_state(folder,state,now)
    if x is None: raise ValueError(reason)
    if not x.get('accepting'):raise ValueError('Executor is busy or paused. No order queued.')
    offer=next((o for o in x.get('valid',[]) if o.get('id')==payload['offer_id'] and o.get('expires',0)>=now),None)
    if not offer or not match_candidate(state,offer): raise ValueError('Offer expired or setup changed. Review the refreshed card.')
    path=folder/('early_click_'+x['session']+'.json')
    try:
        with open(path,'x',encoding='utf-8') as f:
            json.dump(dict(session=x['session'],offer_id=offer['id'],requested_at=now),f)
            f.flush();os.fsync(f.fileno())
    except FileExistsError: raise ValueError('A click is already queued. Check execution status.')
    return {'ok':True,'message':'Request queued. Not yet a broker fill; see execution status.'}


class Desk:
    def __init__(self,folder,session,expected,source):
        self.folder=Path(folder); self.session=session;self.expected=list(expected);self.source=source
        self.registry={};self.feedback=None;self.management=None;self.request_path=self.folder/('early_click_'+session+'.json')

    def note(self, status, message, offer=None):
        self.feedback=dict(status=status,message=message,at=time.time(),symbol=(offer or {}).get('symbol'),model=(offer or {}).get('model'),offer_id=(offer or {}).get('id'))

    def publish(self,status,offers=None,blocked=None,accepting=False):
        now=time.time(); mono=time.monotonic()
        if not accepting: self.registry.clear()
        else: self.registry={k:v for k,v in self.registry.items() if v[0]>=mono}
        # Keep a short grace period for recently displayed previews. Each click
        # is bound to the exact plan the user saw, never an updated price plan.
        current=[]
        for item in offers or []:
            plan,tag,magic=item; token=secrets.token_hex(12)
            public=dict(id=token,symbol=plan['symbol'],model=plan['model'],key=plan['signal_key'],d=plan['d'],
                        entry=plan['entry'],sl=plan['sl'],tp=plan['tp'],volume=plan['volume'],risk=plan['estimated_envelope_risk'],
                        rr=plan['remaining_rr'],missing=plan.get('missing_confirmation',''),expires=now+TTL,
                        kind='manual-confirmed' if plan.get('entry_kind')=='user-initiated-confirmed' else 'early',
                        signal_t=plan.get('signal_t'))
            self.registry[token]=(mono+TTL,public,plan,tag,magic);current.append(public)
        # Bound old previews even in an unusually fast polling loop.
        if len(self.registry)>400:
            self.registry=dict(list(self.registry.items())[-400:])
        try:
            atomic(self.folder/STATE_FILE,dict(version=EXECUTOR_VERSION,session=self.session,account=self.expected,source_id=self.source,
                  heartbeat=now,status=status,accepting=accepting,offers=current,valid=[x[1] for x in self.registry.values()],
                  blocked=(blocked or [])[:100],feedback=self.feedback,management=self.management))
        except PermissionError as error:
            self.registry.clear()
            logging.warning("Early desk publication skipped (WinError %s). Tickets revoked until refresh.",
                            getattr(error, "winerror", None))

    def take(self):
        if not self.request_path.exists():return None
        q=read_json(self.request_path)
        if q is None:
            # File creation is exclusive but writing can still be in progress.
            try:
                if time.time()-self.request_path.stat().st_mtime>TTL:self.request_path.unlink()
            except FileNotFoundError:pass
            return None
        try: self.request_path.unlink()
        except OSError: return None
        token=q.get('offer_id'); x=self.registry.pop(token,None) if isinstance(token,str) else None
        at=q.get('requested_at')
        if q.get('session')!=self.session or x is None or time.monotonic()>x[0] or not isinstance(at,(int,float)) or not 0<=time.time()-at<=TTL:
            self.note('REJECTED','Click expired or already consumed. Nothing sent.',{'id':token});return None
        return x[1:]

    def cancel_queued(self,reason):
        if self.request_path.exists():
            q=read_json(self.request_path) or {}
            try:self.request_path.unlink()
            except OSError:pass
            self.note('REJECTED',reason,{'id':q.get('offer_id')})
        self.registry.clear()
