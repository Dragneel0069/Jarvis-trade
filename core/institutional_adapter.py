"""Additive scanner adapter. Uses existing cache, never calls the MT5 API.
Optional settings live in existing config under the new institutional key.
Spent-POI ledger is separate from config, receipts and browser IndexedDB.
"""
import hashlib
import json
import time
from pathlib import Path
from institutional_engine import NAMES, settings, resolve_twin, offset_seconds
from institutional_strategies import base, scan, live_card, prior_fvg
from institutional_engine import zones
from early_desk import atomic


class InstitutionalAdapter:
    def __init__(self, root):
        self.root=Path(root);self.source=None;self.ledgers={};self.cache={};self.cycle_started=None

    def begin_cycle(self):
        self.cycle_started=time.monotonic()

    def ledger(self,identity,symbol):
        # Account + server, not transient source ID: survives Market Watch sync
        # and restart. No account number or terminal path in filename or content.
        if self.source!=identity:
            self.source=identity;self.ledgers.clear();self.cache.clear()
        k=hashlib.sha256(json.dumps([identity[0],identity[1],symbol],separators=(',',':')).encode()).hexdigest()
        path=self.root/'institutional_state'/('spent_'+k+'.json')
        if k not in self.ledgers:
            if path.exists():
                obj=json.loads(path.read_text(encoding='utf-8'))
                if not isinstance(obj,dict) or obj.get('version')!=1 or not isinstance(obj.get('owners'),dict) or any(not isinstance(x,str) or not isinstance(y,str) for x,y in obj['owners'].items()):
                    raise ValueError('Invalid spent-POI ledger; keep file for inspection')
                self.ledgers[k]=obj['owners']
            else:self.ledgers[k]={}
        return path,self.ledgers[k]

    def models(self,scanner,symbol,data,quote,live,now):
        cfg=settings(scanner.settings.get('institutional'))
        if not cfg['enabled']:return []
        if not live:return [base(m,reason='Waiting for fresh synchronized closed candles') for m in cfg['enabled']]
        # Read twin only if it is already present in this same account's existing
        # scan cache, with changed quote and synchronized M5. No new subscription.
        twin_name,inverse=resolve_twin(symbol,scanner.runtime,cfg)
        twin_item=scanner.runtime.get(twin_name) or {};tc=twin_item.get('caches',{}).get('5m');tq=twin_item.get('quote') or {}
        changed=twin_item.get('changed');tb=None
        if tc is not None and not tc.error and tc.bars and not twin_item.get('quote_error') and changed is not None and 0<=now-changed<=scanner.settings['stale_seconds'] and len(tc.bars)>=100 and tq.get('raw_time') and 0<=tq['raw_time']-tc.bars[-1]['end']<=360 and abs(tq['raw_time']-quote['raw_time'])<=45 and offset_seconds(tq,cfg)==offset_seconds(quote,cfg):
            tb=tc.bars
        # Keep stable price plan between quotes. Revision/time changes, including
        # the twin closing a new bar, invalidate only institutional cache.
        rev=tuple((tf,scanner.runtime[symbol]['caches'][tf].revision,data[tf][-1]['end']) for tf in ('5m','1H','4H','Daily'))
        ck=(scanner.source_id,rev,twin_name,inverse,tc.revision if tb else None,tb[-1]['end'] if tb else None,
            json.dumps(cfg,sort_keys=True),offset_seconds(quote,cfg))
        try:
            path,stored=self.ledger(scanner._identity,symbol)
            cached=self.cache.get(symbol)
            if cached is None or cached[0]!=ck:
                # Do not starve the existing 3-second scanner. Already cached
                # symbols are cheap; deferred ones naturally get the next cycle.
                if self.cycle_started is not None and time.monotonic()-self.cycle_started>1.0:
                    return [base(m,reason='Institutional closed-bar refresh queued; no stale order') for m in cfg['enabled']]
                owners=dict(stored)
                cards=scan(data,quote,cfg,owners,tb,inverse)
                # Compare the video pattern after signal evaluation, outside the decision engine.
                for card in cards:
                    if card.get("model")=="ifvg" and card.get("liquidity_sweep"):
                        gaps=(z for tf in ("5m","15m","1H","4H") for z in zones(data.get(tf,[]),tf,cfg))
                        card["receiving_gap"]=prior_fvg(gaps,card["liquidity_sweep"],card["d"])
                if owners!=stored:
                    # Fail closed on storage failure; no signal without durable lock.
                    path.parent.mkdir(parents=True,exist_ok=True);atomic(path,dict(version=1,owners=owners))
                    stored.clear();stored.update(owners)
                # Preserve original price references on same closed signal even if
                # a twin/HTF refresh occurs between preview and send.
                if cached:
                    old={(c.get('model'),c.get('key'),c.get('signal_t')):c for c in cached[1] if c.get('stage')=='READY'}
                    for c in cards:
                        p=old.get((c.get('model'),c.get('key'),c.get('signal_t')))
                        if p and c.get('stage')=='READY' and all(p.get(k)==c.get(k) for k in ('context_zone','liquidity_sweep','target_reference','zone','stop_anchor')):
                            for k in ('entry','sl','tp','rr','stop_pct','tp1','initialSL','stop_buffer'):
                                c[k]=p[k]
                self.cache[symbol]=(ck,cards)
            else:cards=cached[1]
            out=[]
            for c in cards:
                v=live_card(c,data,quote,cfg)
                v['smtTwin']=twin_name;v['smtTwinOnline']=bool(tb);v['smtInverse']=inverse
                # Strict SMT eligibility cannot outlive the live twin feed.
                if c['model']=='wyckoff' and not tb and v['stage']=='READY':
                    v.update(stage='REVIEW',reason='Twin feed offline; automatic Wyckoff entry blocked.',smtConfirmed=False,smtStatus='offline')
                out.append(v)
            return out
        except Exception as ex:
            # Isolate optional modules: existing SMC output and alerts remain live.
            return [base(m,reason='Institutional module paused: '+type(ex).__name__+' — '+str(ex)[:180]) for m in cfg['enabled']]
