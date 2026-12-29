"""Loepende papirhandel. Henter nye ferdige candles, spiller dem gjennom motoren og lagrer status.json.
Hver candle behandles noeyaktig en gang, saa forsinkede kjoeringer gir samme resultat."""
import json,os,time,urllib.request
import pandas as pd
from bot import *
Q=pd.Timedelta(minutes=15); FELT=['kont','pos','ko','salg','handler','gebyr','dag','d0','stopp']
NAVN={'BTC-USD':'Bitcoin','ETH-USD':'Ethereum','SOL-USD':'Solana','NVDAxUSD':'Nvidia','AAPLxUSD':'Apple','GOOGLxUSD':'Alphabet','TSLAxUSD':'Tesla'}
def get(u):
    for n in range(4):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'papirbot'}),timeout=30))
        except Exception as e: err=e; time.sleep(3*(n+1))
    raise err
def nye(s,fra,til):
    """ferdige candles med starttid i (fra, til]"""
    if s.endswith('-USD'):
        r=[];t=fra+Q; f='%Y-%m-%dT%H:%M:%SZ'
        while t<=til:
            e=min(t+Q*290,til)
            r+=[(x[0],x[3],x[2],x[1],x[4],x[5]) for x in get(f'https://api.exchange.coinbase.com/products/{s}/candles?granularity=900&start={t.strftime(f)}&end={e.strftime(f)}')]
            t=e+Q; time.sleep(.3)
    else:
        a=get(f'https://api.kraken.com/0/public/OHLC?pair={s}&interval=15&asset_class=tokenized_asset')
        if a['error']: raise RuntimeError(str(a['error']))
        k=[v for n,v in a['result'].items() if n!='last'][0]; time.sleep(1.2)
        r=[(x[0],*map(float,(x[1],x[2],x[3],x[4],x[6]))) for x in k if x[7]>0]
    d=pd.DataFrame(r,columns=['t','open','high','low','close','volume']).astype(float); d.index=pd.to_datetime(d.t,unit='s',utc=True); d.index.name='t'
    d=d.drop(columns='t').sort_index(); d=d[~d.index.duplicated()]
    return d[(d.index>fra)&(d.index<=til)]
def ny_status(m,siste): return {'start':str(siste),'siste':str(siste),'hold0':None,'hold':[],'konti':{f'{st}|{f}':{'data':None,'kurve':[]} for st in STRAT for f in (3,0)}}
def fremover(S,raw,m,hi):
    """Spiller alle candles etter S['siste'] til og med hi"""
    g,dag,slutt,ut=forbered(raw,m,hi); fra=int(g.searchsorted(pd.Timestamp(S['siste']),side='right')); n=len(g)
    lukk={s:x.close.to_numpy() for s,x in ut.items()}
    if S['hold0'] is None: S['hold0']={s:float(c[fra-1]) for s,c in lukk.items()}
    hver=16 if m=='krypto' else 4
    hold=lambda i: round(sum(c[i]/S['hold0'][s] for s,c in lukk.items())/len(lukk)*START)
    for navn,K in S['konti'].items():
        st,f=navn.split('|'); k=Konto(st,m,filter=int(f))
        if K['data']:
            for a in FELT: setattr(k,a,K['data'][a])
        M={s:matrise(x.iloc[fra:],st) for s,x in ut.items()}; e=None
        for i in range(fra,n):
            e=k.steg(g[i],dag[i],bool(slutt[i]),{s:M[s][i-fra] for s in M})
            if i%1==0 and int(g[i].timestamp()//900)%hver==0: K['kurve'].append([int(g[i].timestamp()),round(e)])
        K['data']={a:getattr(k,a) for a in FELT}
        if n: K['verdi']=round(k.verdi({s:float(c[-1]) for s,c in lukk.items()}),2)
    for i in range(fra,n):
        if int(g[i].timestamp()//900)%hver==0: S['hold'].append([int(g[i].timestamp()),hold(i)])
    if n: S['hold_naa']=hold(n-1); S['kurs']={s:float(c[-1]) for s,c in lukk.items()}
    S['siste']=str(hi)
    return n-fra
def hoved():
    naa=pd.Timestamp.now(tz='UTC'); hi=(naa-pd.Timedelta(seconds=60)).floor('15min')-Q
    S=json.load(open('status.json')) if os.path.exists('status.json') else {'marked':{}}
    feil={}
    for m,M in MARKED.items():
        try:
            raw={}
            for s in M['sym']:
                d=pd.read_csv(f'data/{s}.csv',index_col=0,parse_dates=True)[['open','high','low','close','volume']]
                d=pd.concat([d,nye(s,d.index[-1],hi)]); raw[s]=d[d.index>hi-pd.Timedelta(days=45)]
            if m not in S['marked']: S['marked'][m]=ny_status(m,hi)
            n=fremover(S['marked'][m],raw,m,hi); print(m,'nye candles',n,'til',hi)
            for s,d in raw.items(): d.to_csv(f'data/{s}.csv')
        except Exception as e: feil[m]=f'{type(e).__name__}'; print('FEIL',m,repr(e))
    S['oppdatert']=int(naa.timestamp()); S['feil']=feil; S['navn']=NAVN
    json.dump(S,open('status.json','w'),separators=(',',':'),default=float)
    if len(feil)==len(MARKED): raise SystemExit('Ingen kilder svarte')
if __name__=='__main__': hoved()
