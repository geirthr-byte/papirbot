"""Papirbot: samme motor for historisk test og loepende drift. Kun liksompenger, ingen ordre sendes noe sted.
Signal beregnes naar en candle er ferdig; handelen skjer paa aapningskursen i NESTE candle."""
import numpy as np, pandas as pd
START=100_000.
MARKED={
 'krypto':{'sym':['BTC-USD','ETH-USD','SOL-USD'],'pst':.0035,'min':0,'glid':.0002},   # Kraken Pro taker, trinn 4
 'tech':{'sym':['NVDAxUSD','AAPLxUSD','GOOGLxUSD','TSLAxUSD'],'pst':.001,'min':99,'glid':.0003}} # Nordnet utenfor Norden
STRAT=['utbrudd','tilbakefall','trend']
RISIKO=.01; MAKSPOS=.5; MAKSANT=2; DAGSTAP=-.03
FRI={'2026-01-01','2026-01-19','2026-02-16','2026-04-03','2026-05-25','2026-06-19','2026-07-03','2026-09-07','2026-11-26','2026-12-25'}
FRI|={'2027-01-01','2027-01-18','2027-02-15','2027-03-26','2027-05-31','2027-06-18','2027-07-05','2027-09-06','2027-11-25','2027-12-24'}
HALV={'2026-11-27','2026-12-24','2027-11-26'}
def forbered(raw,marked,hi=None):
    """raw: {sym: df} -> felles rutenett, indikatorer (kun bakoverskuende)"""
    lo=max(d.index[0] for d in raw.values()); hi=hi if hi is not None else max(d.index[-1] for d in raw.values())
    g=pd.date_range(lo.ceil('15min'),hi,freq='15min')
    if marked=='tech':
        n=g.tz_convert('America/New_York'); m=n.hour*60+n.minute; dag=n.strftime('%Y-%m-%d')
        slutt=np.where(dag.isin(HALV),780,960)
        ok=(n.weekday<5)&(m>=570)&(m<slutt)&~dag.isin(FRI); g=g[ok]; dag=dag[ok]; siste=(m+15==slutt)[ok]
    else: dag=g.strftime('%Y-%m-%d'); siste=np.asarray((g.hour==23)&(g.minute==45))
    ut={}
    for s,d in raw.items():
        c0=d.close.reindex(d.index.union(g)).ffill().reindex(g); x=d.reindex(g); tom=x.close.isna()
        for k in('open','high','low','close'): x[k]=x[k].where(~tom,c0)
        # enkelthandler langt utenfor kroppen i candlen er feilhandler i tynne markeder
        if marked=='tech':
            x['low']=np.maximum(x.low,np.minimum(x.open,x.close)*.98); x['high']=np.minimum(x.high,np.maximum(x.open,x.close)*1.02)
        c=x.close; pc=c.shift(); tr=pd.concat([x.high-x.low,(x.high-pc).abs(),(x.low-pc).abs()],axis=1).max(axis=1)
        x['atr']=tr.rolling(28).mean(); x['sma']=c.rolling(20).mean(); sd=c.rolling(20).std()
        x['lang']=c.rolling(200).mean(); e1=c.ewm(span=12,adjust=False).mean(); e2=c.ewm(span=48,adjust=False).mean(); 
        opp=e1>e2; hh=x.high.rolling(20).max().shift()
        x['b_utbrudd']=(c>hh)&(pc<=hh.shift()); x['b_tilbakefall']=(c<x.sma-2*sd)&(c>x.lang); x['b_trend']=opp&~opp.shift(fill_value=True)
        x['s_utbrudd']=False; x['s_tilbakefall']=c>=x.sma; x['s_trend']=~opp
        x.loc[x.lang.isna()|tom,['b_utbrudd','b_tilbakefall','b_trend']]=False
        ut[s]=x
    return g,np.asarray(dag),siste,ut
class Konto:
    def __init__(s,strat,marked,kost=None,rng=None,p=0,filter=0):
        m=MARKED[marked]; s.strat,s.marked,s.rng,s.p=strat,marked,rng,p
        s.pst,s.min,s.glid=kost if kost else (m['pst'],m['min'],m['glid'])
        s.filter=filter; s.kont=START; s.pos={}; s.ko=[]; s.salg=[]; s.handler=[]; s.gebyr=0.; s.dag=None; s.d0=START; s.stopp=False
    def fee(s,v): f=max(v*s.pst,s.min); s.gebyr+=f; return f
    def selg(s,sym,kurs,t,hvorfor):
        q=s.pos.pop(sym); k=kurs*(1-s.glid); v=q['n']*k; f=s.fee(v); s.kont+=v-f
        s.handler.append(dict(symbol=sym,inn=q['t'],ut=str(t),kjop=q['k'],salg=k,belop=q['v'],resultat=v-f-q['v']-q['f'],grunn=hvorfor))
    def verdi(s,pris): return s.kont+sum(q['n']*pris[y] for y,q in s.pos.items())
    def steg(s,t,dag,siste,B):
        """B[sym]=(open,high,low,close,atr,kjoepssignal,salgssignal)"""
        if dag!=s.dag: s.dag=dag; s.d0=s.verdi({y:B[y][0] for y in B}); s.stopp=False
        for y in s.salg:
            if y in s.pos: s.selg(y,B[y][0],t,'signal')
        for y,atr in s.ko:
            if y in s.pos or len(s.pos)>=MAKSANT or s.stopp or siste: continue
            k=B[y][0]*(1+s.glid); eq=s.verdi({z:B[z][0] for z in B}); v=min(eq*RISIKO/(2*atr/k),eq*MAKSPOS,s.kont*.98)
            if v<1000: continue
            tur=2*(max(s.pst,s.min/v)+s.glid)   # kostnad tur-retur
            if s.filter and 2*atr/k<s.filter*tur: continue
            f=s.fee(v); s.kont-=v+f; s.pos[y]=dict(n=v/k,k=k,v=v,f=f,t=str(t),stopp=k-2*atr)
        s.ko=[]; s.salg=[]
        for y in list(s.pos):
            o,h,l,c,a,_,ex=B[y]; q=s.pos[y]
            if l<=q['stopp']: s.selg(y,min(o,q['stopp']),t,'stop-loss')
            elif siste: s.selg(y,c,t,'dagslutt')
            else:
                q['stopp']=max(q['stopp'],c-3*a) if s.strat!='tilbakefall' else q['stopp']
                if ex: s.salg.append(y)
        e=s.verdi({y:B[y][3] for y in B})
        if e/s.d0-1<=DAGSTAP and not s.stopp:
            s.stopp=True; s.salg=list(s.pos)
        if not s.stopp and not siste:
            for y in B:
                b=B[y]
                if (s.rng.random()<s.p if s.rng else b[5]) and b[4]>0 and y not in s.pos: s.ko.append((y,b[4]))
        return e
def matrise(x,strat):
    st=strat if strat in STRAT else 'utbrudd'
    return list(zip(*[x[k].to_numpy().tolist() for k in('open','high','low','close','atr','b_'+st,'s_'+st)]))
def kjor(P,strat,marked,**kw):
    g,dag,siste,ut=P; k=Konto(strat,marked,**kw); M={y:matrise(x,strat) for y,x in ut.items()}; e=np.empty(len(g))
    for i in range(len(g)): e[i]=k.steg(g[i],dag[i],bool(siste[i]),{y:M[y][i] for y in M})
    return k,pd.Series(e,index=g)
def les(marked): return {s:pd.read_csv(f'data/{s}.csv',index_col=0,parse_dates=True)[['open','high','low','close','volume']] for s in MARKED[marked]['sym']}
