import numpy as np, sys
from sklearn.metrics import average_precision_score as ap
from sklearn.ensemble import HistGradientBoostingClassifier as H
z=np.load(sys.argv[1]); y=z["y"].astype(int); n=len(y)
mn,mx,ptr,R,E=z["min_slot"],z["max_slot"],z["seq_ptr"],z["seq_rows"],z["pool_edges"]
L=np.diff(ptr).astype(float); pdeg=np.bincount(E[:,0],minlength=n).astype(float)
bins=[1,2,3,5,10,30,100,300,1e9]
print("P(label=1 | number of txs):")
for a,b in zip(bins[:-1],bins[1:]):
    m=(L>=a)&(L<b); print(f"  [{a:g},{b:g}) n={m.sum():6d} pos rate={y[m].mean():.4f}")
# 12 tab features as trainer
T=np.zeros((n,12))
for i in range(n):
    r=R[ptr[i]:ptr[i+1],:4]
    if len(r)==0: continue
    a=r[-32:]; T[i,0]=np.log1p(len(r)); T[i,1:5]=a.mean(0); T[i,5:9]=a.std(0)
T[:,9]=np.log1p(pdeg)
c=int(np.quantile(mx,.7)); tr=mx<=c; te=mn>c
for name,cols in [("length only",[0]),("all 12 tab",list(range(12))),("all but length",list(range(1,12)))]:
    s=[]
    for seed in range(3):
        clf=H(max_iter=300,learning_rate=0.05,max_depth=6,early_stopping=True,n_iter_no_change=15,random_state=seed).fit(T[tr][:,cols],y[tr])
        s.append(ap(y[te],clf.predict_proba(T[te][:,cols])[:,1]))
    print(f"GBDT temporal70 {name:15s} AUPRC {np.mean(s):.3f}")
# within activity strata: does anything beyond length help? AUPRC of GBDT(all but length) among wallets with L>=10
m=te&(L>=10); clf=H(max_iter=300,learning_rate=0.05,max_depth=6,random_state=0).fit(T[tr&(L>=10)][:,1:],y[tr&(L>=10)])
print("among wallets with >=10 txs: test prev %.3f, AUPRC length %.3f, GBDT non-length %.3f"%(y[m].mean(),ap(y[m],L[m]),ap(y[m],clf.predict_proba(T[m][:,1:])[:,1])))
