import numpy as np, collections, sys
from sklearn.metrics import average_precision_score as ap
z=np.load(sys.argv[1]); y=z["y"].astype(int); n=len(y)
mn,mx,ptr,R,E=z["min_slot"],z["max_slot"],z["seq_ptr"],z["seq_rows"],z["pool_edges"]
L=np.diff(ptr).astype(float); pdeg=np.bincount(E[:,0],minlength=n).astype(float)
print("n",n,"pos",y.sum(),"prev %.4f"%y.mean(),"epochs",mn.min()//432000,mx.max()//432000, "programs",list(z["program"]))
for lab in (0,1):
    m=y==lab; print(" label",lab,"seqlen p10/50/90/99",np.percentile(L[m],[10,50,90,99]),"len1 %.3f"%(L[m]==1).mean(),"pooldeg p50/90",np.percentile(pdeg[m],[50,90]),"no-pool %.3f"%(pdeg[m]==0).mean())
print(" seq feature std",R[:,:4].std(0).round(4),"unique fee vals",len(np.unique(R[:,2])),"failed mean",R[:,3].mean())
# per-wallet fee constant?
fee_var=np.array([R[ptr[i]:ptr[i+1],2].std() if L[i]>1 else 0 for i in range(0,n,20)]); print(" share wallets with constant fee %.3f"%(fee_var==0).mean())
# temporal splits exactly as trainer
def temporal(q):
    c=int(np.quantile(mx,q)); return mx<=c, mn>c
def pattern(cands,seed):
    rng=np.random.default_rng(seed)
    for c in cands:
        if c.sum()<5 or (~c).sum()<20: continue
        te=c|((~c)&(rng.random(n)<0.15)); tr=~te
        if (y[tr]==1).sum()>=3 and (y[te]==1).sum()>=3: return tr,te,c
q90=max(5.0,np.quantile(L,0.9)); q80=max(2.0,np.quantile(L,0.8))
splits={"temporal70":temporal(.70),"temporal75":temporal(.75),
 "lopo(seqlen>=q90=%g)"%q90:pattern([np.zeros(n,bool),L>=q90,L>=q80],0)[:2],
 "multiwallet(pooldeg>=3)":pattern([np.zeros(n,bool),pdeg>=3,pdeg>=max(2,np.quantile(pdeg,.85))],0)[:2]}
for s,(tr,te) in splits.items():
    yt=y[te]; ytr=y[tr]
    # pool prior from train labels
    cnt=np.zeros((len(z["pool"]),2))
    m=tr[E[:,0]]; np.add.at(cnt,(E[m,1],0),y[E[m,0]]); np.add.at(cnt,(E[m,1],1),1)
    rate=(cnt[:,0]+0.01)/(cnt[:,1]+1); pr=np.zeros(n); k=np.zeros(n); np.add.at(pr,E[:,0],rate[E[:,1]]); np.add.at(k,E[:,0],1); pr=pr/np.maximum(k,1)
    # wallet seen in train? (temporal split excludes overlap)
    print(f"{s:28s} train n={tr.sum()} pos={ytr.sum()} ({ytr.mean():.4f}) | test n={te.sum()} pos={yt.sum()} ({yt.mean():.4f})"
          f" | AUPRC seqlen {ap(yt,L[te]):.3f} pooldeg {ap(yt,pdeg[te]):.3f} poolprior {ap(yt,pr[te]):.3f} random {yt.mean():.3f}")
