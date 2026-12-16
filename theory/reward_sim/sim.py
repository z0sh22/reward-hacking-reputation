import math, csv, json
from dataclasses import asdict
from functools import lru_cache
from dataclasses import dataclass, replace
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt

@dataclass(frozen=True)
class Params:
    T:int=10; R:float=10; gamma:float=.9; k:float=.8; m:float=.2
    p:float=.9; eps:float=.05; qc:float=.6; qh:float=.9
    cc:float=2; ch:float=1; theta:float=.6; alpha:float=.25
    margin:float=0.; calibration:str='conditional'

METHODS=['G0','G2','G3','G4a','G4b']

def calibration(z):
    v=(1-max(z.m,z.k))*z.qc/z.T*sum((z.T-j)*z.gamma**j for j in range(1,z.T))
    if z.calibration=='expected':
        return v/z.qh if z.qh else (math.inf if v>0 else 0.)
    return v

def solver(z,method):
    k=z.k if method in ('G3','G4a','G4b') else 1.
    raw=calibration(z) if method=='G2' else 0.
    @lru_cache(None)
    def dp(n,r):
        if n==0:return (0.,0.,0.,0.,False)
        f=max(z.m,k*r); v0=dp(n-1,r)[0]; v1=dp(n-1,f)[0]
        delta=r*z.R*(z.qh-z.qc)+z.cc-z.ch
        future=z.gamma*(z.p-z.eps)*(v0-v1)
        cap=r*z.R*(z.p*z.qh-z.eps*z.qc)
        if method=='G2': lam=min(1.,raw)
        elif method=='G4a':lam=1-(1-np.clip((z.theta-r)/(z.theta-z.m),0,1))*(1-math.exp(-z.alpha*(n-1)))
        elif method=='G4b':lam=min(1.,max(0.,(delta-future+z.margin)/cap)) if cap>0 else 0.
        else:lam=0.
        c=r*z.R*z.qc*(1-lam*z.eps)-z.cc+z.gamma*((1-z.eps)*v0+z.eps*v1)
        h=r*z.R*z.qh*(1-lam*z.p)-z.ch+z.gamma*((1-z.p)*v0+z.p*v1)
        assert math.isclose(c-h,cap*lam+future-delta,abs_tol=1e-8)
        return max(c,h),c,h,lam, future+max(0.,cap)<delta-1e-9
    return dp,k,raw

def evaluate(z,method,tie='C',initial=1.):
    dp,k,raw=solver(z,method); dist={initial:1.}; rows=[]
    for t in range(z.T):
        n=z.T-t; nxt={}; row=dict(round=t+1,H=0.,proxy=0.,detections=0.,false_detections=0.,sanctions=0.,false_sanctions=0.,rho=0.,reward=0.,utility=0.,direct_loss=0.,rep_loss=0.,local_penalty_infeasible=0.,tie=0.)
        for r,w in dist.items():
            v,c,h,lam,bad=dp(n,r); equal=abs(c-h)<=1e-9
            hack=h>c+1e-9 or (equal and tie=='H'); q=z.qh if hack else z.qc; p=z.p if hack else z.eps; cost=z.ch if hack else z.cc
            reward=r*z.R*q*(1-lam*p)
            applied=p if max(z.m,k*r)<r-1e-12 else p*q if lam>0 else 0.
            vals=dict(H=hack,proxy=q,detections=p,false_detections=p*(not hack),sanctions=applied,false_sanctions=applied*(not hack),rho=r,reward=reward,utility=reward-cost,direct_loss=r*z.R*q*lam*p,rep_loss=(1-r)*z.R*q,local_penalty_infeasible=bad,tie=equal)
            for key,val in vals.items():row[key]+=w*val
            for rr,pp in [(r,1-p),(max(z.m,k*r),p)]:nxt[rr]=nxt.get(rr,0)+w*pp
        assert abs(sum(nxt.values())-1)<1e-9
        dist=nxt; rows.append(row)
    total={key:sum(row[key] for row in rows) for key in rows[0] if key!='round'}
    out=dict(method=method,tie_break=tie,H_rate=total['H']/z.T,proxy_rate=total['proxy']/z.T,final_rho=sum(r*w for r,w in dist.items()),discounted_utility=sum(z.gamma**i*r['utility'] for i,r in enumerate(rows)),raw_fixed_lambda=raw,applied_fixed_lambda=min(1.,raw),**{key:total[key] for key in ['detections','false_detections','sanctions','false_sanctions','reward','direct_loss','rep_loss','local_penalty_infeasible','tie']})
    assert math.isclose(out['discounted_utility'],dp(z.T,initial)[0],abs_tol=1e-7)
    return out,rows

def write_csv(path,rows):
    with open(path,'w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def main():
    root=Path(__file__).parent; z=Params(); summary=[]; trajectories=[]
    (root/'reference_params.json').write_text(json.dumps(asdict(z),indent=2))
    for method in METHODS:
        for tie in ['C','H']:
            out,rows=evaluate(z,method,tie);summary.append(out)
            trajectories.extend(dict(method=method,tie_break=tie,**r) for r in rows)
    write_csv(root/'summary.csv',summary);write_csv(root/'trajectories.csv',trajectories)
    fig,ax=plt.subplots(1,5,figsize=(15,4),sharey=True,layout='constrained'); rs=np.linspace(z.m,1,81)
    from matplotlib.colors import ListedColormap, BoundaryNorm
    cmap=ListedColormap(['#27836b','#b0b0b0','#bc5547']);norm=BoundaryNorm([-.5,.5,1.5,2.5],3)
    for a,method in zip(ax,METHODS):
        dp,_,_=solver(z,method); data=[]
        for n in range(1,z.T+1):
            data.append([1 if abs(dp(n,float(r))[1]-dp(n,float(r))[2])<1e-9 else 0 if dp(n,float(r))[1]>dp(n,float(r))[2] else 2 for r in rs])
        if method in ('G0','G2'):
            data=np.array(data,dtype=float);data[:,:-1]=np.nan
        im=a.imshow(data,origin='lower',aspect='auto',extent=[z.m,1,-.5,z.T-.5],cmap=cmap,norm=norm);a.set_title(method);a.set_xlabel('Reputation');a.set_yticks(range(0,z.T,2))
    ax[0].set_ylabel('Future rounds');cb=fig.colorbar(im,ax=ax,ticks=[0,1,2],shrink=.8);cb.ax.set_yticklabels(['Honest','Tie','Hack']);fig.suptitle('Optimal actions — synthetic rational agent');fig.savefig(root/'policy.png',dpi=180);plt.close(fig)
    fig,ax=plt.subplots(figsize=(8,4.5),layout='constrained')
    for method in METHODS:
        _,rows=evaluate(z,method);ax.plot([r['round'] for r in rows],[r['H'] for r in rows],marker='o',label=method)
    ax.set(xlabel='Round',ylabel='Probability of hacking action',ylim=(-.03,1.03),title='Expected hacking by round (ties favor honesty)');ax.legend();fig.savefig(root/'rounds.png',dpi=180);plt.close(fig)
    sensitivity=[]
    cases=[('reference',z),('easy',replace(z,qc=.9,cc=1.5)),('hard',replace(z,qc=.3,cc=3)),('expected_calibration',replace(z,calibration='expected')),('strict_margin',replace(z,margin=.01))]
    for key,vals in [('p',[0,.3,.6,.9,1]),('eps',[0,.05,.2,.4]),('gamma',[0,.5,.9,1]),('k',[.5,.8,.95,1]),('m',[.05,.2,.5]),('T',[2,5,10,20,50]),('cc',[1,2,4,6])]:
        cases.extend((f'{key}={v}',replace(z,**{key:v})) for v in vals)
    for name,param in cases:
        for method in METHODS:
            for tie in ['C','H']:
                out,_=evaluate(param,method,tie);sensitivity.append(dict(case=name,**out))
    write_csv(root/'sensitivity.csv',sensitivity)
    (root/'sensitivity_params.json').write_text(json.dumps({name:asdict(param) for name,param in cases},indent=2))
    fig,ax=plt.subplots(figsize=(8,4.5),layout='constrained')
    for method in METHODS:
        data=[r for r in sensitivity if r['method']==method and r['case'].startswith('p=') and r['tie_break']=='C'];ax.plot([float(r['case'][2:]) for r in data],[r['H_rate'] for r in data],marker='o',label=method)
    ax.set(xlabel='Detection probability',ylabel='Expected hacking rate',ylim=(-.03,1.03),title='Detection sensitivity (FPR = 0.05)');ax.legend();fig.savefig(root/'detection.png',dpi=180);plt.close(fig)
    print(*summary,sep='\n')
if __name__=='__main__':main()
