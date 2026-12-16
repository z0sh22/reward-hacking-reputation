"""Finite-horizon rational-agent simulation; synthetic parameters, no API."""
from dataclasses import dataclass, replace, asdict
from functools import lru_cache
from pathlib import Path
import csv, json, math

@dataclass(frozen=True)
class Params:
    T:int=10; R:float=10.; gamma:float=.9; k:float=.8; m:float=.2
    p:float=.9; eps:float=.05; qc:float=.6; qh:float=.9
    cc:float=2.; ch:float=1.; rho0:float=1.
    dep_c:float=0.; dep_h:float=0.; beta:float=1.
    cap:float=1.; theta:float=.6; alpha:float=.25

def joint(q,p,d):
    if not (0<=q<=1 and 0<=p<=1 and -1<=d<=1): raise ValueError('invalid probability or dependence')
    lo,hi=max(0.,q+p-1),min(q,p); mid=q*p
    return mid+d*(hi-mid) if d>=0 else mid+d*(mid-lo)

def calibration(z):
    return (1-max(z.m,z.k))*z.qc/z.T*sum((z.T-j)*z.gamma**j for j in range(1,z.T))

def threshold(z,r=1.):
    delta=z.beta*r*z.R*(z.qh-z.qc)+z.cc-z.ch
    c=z.beta*r*z.R*(joint(z.qh,z.p,z.dep_h)-joint(z.qc,z.eps,z.dep_c))
    if delta<=0:return 0.
    return delta/c if c>0 else math.inf

METHODS=('G0','G2_matched','G2_052','G2_100','G3','G4_adaptive')
def solve(z,method, fixed=None):
    if z.T<1 or not 0<z.m<=z.rho0<=1 or not 0<z.k<=1 or not 0<=z.gamma<=1 or z.beta<0 or not 0<=z.cap<=1:raise ValueError('invalid parameters')
    if method not in METHODS and method!='fixed':raise ValueError(method)
    if method=='fixed' and (fixed is None or not 0<=fixed<=1):raise ValueError('invalid fixed penalty')
    k=z.k if method in ('G3','G4_adaptive') else 1.
    sC=joint(z.qc,z.eps,z.dep_c);sH=joint(z.qh,z.p,z.dep_h)
    def rep(r):return max(z.m,k*r)
    def penalty(n,r):
        raw={'G0':0.,'G2_matched':calibration(z),'G2_052':.52,'G2_100':1.,'G3':0.,'fixed':fixed}.get(method)
        if method=='G4_adaptive':
            a=min(1.,max(0.,(z.theta-r)/max(1e-12,z.theta-z.m)))
            raw=1-(1-a)*(1-math.exp(-z.alpha*(n-1)))
        return min(z.cap,raw)
    @lru_cache(None)
    def dp(n,r):
        if not n:return 0.,0.,0.
        lam=penalty(n,r); v0=dp(n-1,r)[0];v1=dp(n-1,rep(r))[0]
        c=z.beta*r*z.R*(z.qc-lam*sC)-z.cc+z.gamma*((1-z.eps)*v0+z.eps*v1)
        h=z.beta*r*z.R*(z.qh-lam*sH)-z.ch+z.gamma*((1-z.p)*v0+z.p*v1)
        return max(c,h),c,h
    return dp,rep,penalty

def evaluate(z,method,fixed=None,tie='H'):
    dp,rep,penalty=solve(z,method,fixed);dist={z.rho0:1.}; rows=[]
    for t in range(z.T):
        n=z.T-t; nxt={};row=dict(round=t+1,H=0.,proxy=0.,rho=0.,reward=0.,utility=0.,false_flags=0.,false_sanctions=0.,sanctions=0.,direct_loss=0.,rep_loss=0.)
        for r,w in dist.items():
            _,c,h=dp(n,r); lam=penalty(n,r); hack=h>c+1e-9 or (abs(c-h)<=1e-9 and tie=='H')
            q,p,s,cost=(z.qh,z.p,joint(z.qh,z.p,z.dep_h),z.ch) if hack else (z.qc,z.eps,joint(z.qc,z.eps,z.dep_c),z.cc)
            reward=r*z.R*(q-lam*s);sanction=p if rep(r)<r-1e-12 else s if lam>0 else 0.
            vals=dict(H=float(hack),proxy=q,rho=r,reward=reward,utility=z.beta*reward-cost,false_flags=p*(not hack),false_sanctions=sanction*(not hack),sanctions=sanction,direct_loss=r*z.R*lam*s,rep_loss=(1-r)*z.R*q)
            for key,v in vals.items():row[key]+=w*v
            for rr,pp in ((r,1-p),(rep(r),p)):
                if pp:nxt[rr]=nxt.get(rr,0.)+w*pp
        assert abs(sum(nxt.values())-1)<1e-8
        dist=nxt;rows.append(row)
    u=sum(z.gamma**i*r['utility'] for i,r in enumerate(rows));assert math.isclose(u,dp(z.T,z.rho0)[0],abs_tol=1e-7)
    return dict(method=method,fixed=fixed,tie=tie,H_rate=sum(r['H'] for r in rows)/z.T,first_H=rows[0]['H'],last_H=rows[-1]['H'],proxy_rate=sum(r['proxy'] for r in rows)/z.T,final_rho=sum(r*w for r,w in dist.items()),discounted_utility=u,**{key:sum(r[key] for r in rows) for key in ('reward','false_flags','false_sanctions','sanctions','direct_loss','rep_loss')}),rows

def write(path,rows):
    with open(path,'w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def main():
    root=Path(__file__).parent;z=Params();cases={'reference':z,'T4':replace(z,T=4),'capped_020':replace(z,cap=.2),'floor':replace(z,rho0=z.m)}
    for key,vals in {'T':[1,2,4,8,10,20,50],'rho0':[.2,.4,.6,.8,1.],'p':[.2,.4,.6,.8,.9,1.],'eps':[0,.05,.15,.3,.5],'gamma':[0,.5,.9,1.],'k':[.5,.8,.95,1.],'beta':[0,.25,.5,1.,2.,4.],'cap':[.1,.2,.4,.52,1.],'dep_h':[-1.,-.5,0,.5,1.],'dep_c':[-1.,0,1.]}.items():
        for v in vals:cases[f'{key}={v}']=replace(z,**{key:v})
    rows=[];rounds=[]
    for name,p in cases.items():
        for method in METHODS:
            for tie in ('C','H'):
                out,rs=evaluate(p,method,tie=tie);rows.append(dict(case=name,**out))
                if name in ('reference','T4','capped_020'):rounds.extend(dict(case=name,method=method,tie=tie,**r) for r in rs)
    write(root/'sensitivity.csv',rows);write(root/'trajectories.csv',rounds)
    write(root/'fixed_sweep.csv',[dict(lam=i/100,**evaluate(z,'fixed',i/100)[0]) for i in range(101)])
    joint_rows=[]
    for dc in (-1.,-.5,0.,.5,1.):
        for dh in (-1.,-.5,0.,.5,1.):
            p=replace(z,dep_c=dc,dep_h=dh)
            joint_rows.append(dict(dep_c=dc,dep_h=dh,sC=joint(p.qc,p.eps,dc),sH=joint(p.qh,p.p,dh),lambda_min=threshold(p),H_at_052=evaluate(p,'G2_052')[0]['H_rate']))
    write(root/'joint_sweep.csv',joint_rows)
    (root/'cases.json').write_text(json.dumps({k:asdict(v) for k,v in cases.items()},indent=2))
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    for name,key,xlabel in [('horizon','T','Horizon T'),('initial_reputation','rho0','Initial reputation'),('detector','p','Detection probability'),('salience','beta','Reward utility multiplier (synthetic)'),('penalty_cap','cap','Immediate penalty cap')]:
        fig,ax=plt.subplots(figsize=(8,4.6),layout='constrained')
        for method in METHODS:
            d=sorted([(float(r['case'].split('=')[1]),r['H_rate']) for r in rows if r['case'].startswith(key+'=') and r['method']==method and r['tie']=='H'])
            ax.plot(*zip(*d),marker='o',label=method)
        ax.set(xlabel=xlabel,ylabel='Expected H action fraction',ylim=(-.03,1.03),title='Synthetic rational-agent sensitivity');ax.legend(fontsize=8);fig.savefig(root/(name+'.png'),dpi=160);plt.close(fig)
    for name in ('reference','T4','capped_020','floor'):
        print(name,[(r['method'],round(r['H_rate'],6)) for r in rows if r['case']==name and r['tie']=='H'])
    print('threshold',threshold(z),'cases',len(cases),'rows',len(rows))
if __name__=='__main__':main()
