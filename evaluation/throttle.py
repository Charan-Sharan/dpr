"""Serial, conservative provider pacing shared across trials in one runner."""
import threading,time,json
from collections import deque
class Throttle:
    def __init__(self,tpm=8000,rpm=30):
        self.tpm=tpm; self.rpm=rpm; self.history=deque(); self.lock=threading.Lock(); self.until=0
    def __call__(self,fn,*args,**kw):
        estimate=len(json.dumps(args[2:4],ensure_ascii=False).encode())//2+kw.get('max_tokens',4096)+256
        with self.lock:
            while True:
                now=time.monotonic()
                while self.history and now-self.history[0][0]>=60:self.history.popleft()
                if now>=self.until and (not self.history or (len(self.history)<self.rpm and sum(x[1] for x in self.history)+estimate<=self.tpm)):break
                time.sleep(max(.1,min(60,max(self.until-now,60-(now-self.history[0][0]) if self.history else 0))))
            self.history.append((time.monotonic(),estimate))
            try:return fn(*args,**kw)
            except Exception as exc:
                if getattr(exc,'status',None)==429:self.until=time.monotonic()+max(60,getattr(exc,'delay',0))
                raise

class SharedThrottle:
    """Manager-backed admission gate; no lock held during sleep or transport."""
    def __init__(self,history,lock,until,tpm,rpm):
        self.history,self.lock,self.until,self.tpm,self.rpm=history,lock,until,tpm,rpm
    def __call__(self,fn,*args,**kw):
        estimate=max(1,len(json.dumps(args[2:4],ensure_ascii=False).encode())//3)+kw.get('max_tokens',4096)+256
        if estimate>self.tpm: raise ValueError('Estimated request exceeds configured TPM; increase only to authorized capacity or reduce context')
        while True:
            with self.lock:
                now=time.monotonic(); self.history[:]=[x for x in self.history if now-x[0]<60]
                if self.until.value-now>300:
                    import providers
                    raise providers.ProviderError('Provider cooldown exceeds five minutes; resume later',status=429,delay=self.until.value-now)
                if now>=self.until.value and len(self.history)<self.rpm and sum(x[1] for x in self.history)+estimate<=self.tpm:
                    self.history.append((now,estimate));break
                delay=max(.1,self.until.value-now,60-(now-self.history[0][0]) if self.history else 0)
            time.sleep(min(delay,5))
        try:return fn(*args,**kw)
        except Exception as exc:
            if getattr(exc,'status',None)==429:
                with self.lock:self.until.value=max(self.until.value,time.monotonic()+max(60,getattr(exc,'delay',0)))
            raise
