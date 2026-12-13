import json,gzip,csv,math,random,collections as C
from pathlib import Path
import pyarrow.parquet as pq
D=Path("/home/dungtrt/solanamev/data")
L={int(k):v for k,v in json.load(open(D/"tierb_v2_common_379440/leader_map.json")).items()}
import sys; sys.path[:0]=["/home/dungtrt/solanamev/repo/research/solana/"+x for x in("causal","detection")]
from run_tierb_bam_did import load_bam_adoption_map
flat,fb=load_bam_adoption_map(D/"validator_epoch_bam.csv.gz"); known=set(fb); first={k:v for k,v in fb.items() if v is not None}
print("validators",len(known),"adopters",len(first),"first epoch quantiles",[sorted(first.values())[int(q*(len(first)-1))] for q in(0,.1,.5,.9,1)])
case=C.Counter(); cl=C.defaultdict(lambda:[0]*8)
main={}
for s in("dev","holdout"):
    for l in open(D/f"strict_rule_v1/{s}/cases.jsonl"):
        c=json.loads(l)
        if c["tier"]=="same_slot_adjacent": main.setdefault(c["range"],[]).append(c["slot"])
G=C.defaultdict(lambda:[0,0,0]); E=C.defaultdict(lambda:[0,0,0,0])
B0=min(first.values())
for f in sorted(Path("/datastore/dungtrt/solanamev_tierb_events_v2").glob("*/*.parquet")):
    t=pq.read_table(f,columns=["slot"]); m={k.decode():v.decode() for k,v in t.schema.metadata.items() if k in(b"lo",b"hi",b"range",b"epoch")}; lo,hi,e=int(m["lo"]),int(m["hi"]),int(m["epoch"])
    n=C.Counter(s for s in t["slot"].to_pylist() if lo<=s<=hi); k=C.Counter(main.get(m["range"],[]))
    for s in range(lo,hi+1):
        v=L.get(s//4); 
        if v is None or v not in known: g="unknown"
        else: g="adopter_after" if v in first and e>=first[v] else "adopter_before" if v in first else "never"
        era="pre-BAM epochs" if e<B0 else "BAM epochs"
        G[(era,g)][0]+=n[s]; G[(era,g)][1]+=k[s]; G[(era,g)][2]+=1
        E[e][0]+=n[s];E[e][1]+=k[s]
for x in sorted(G): print(x,"swaps",G[x][0],"cases",G[x][1],"slots",G[x][2])
print("first BAM epoch",B0); print({e:v[1] for e,v in sorted(E.items())})
# overdispersion of cases over ranges within BAM epochs
P=[(e,v[0],v[1]) for e,v in E.items() if e>=B0]; print("BAM-era epochs",len(P),"cases",sum(x[2] for x in P))
a=G[("BAM epochs","adopter_after")]; b=G[("BAM epochs","adopter_before")]; nv=G[("BAM epochs","never")]
ra=(a[1]+b[1]+nv[1])/(a[0]+b[0]+nv[0])
for scale in(1,4648/546):
    A=a[0]*scale*ra; Bc=(b[0]+nv[0])*scale*ra
    for phi in(1,3):
        se=math.sqrt(phi*(1/max(A,1e-9)+1/max(Bc,1e-9))); d=(1.96+.84)*se
        print("scale %.1f phi %d expected cases BAM %.1f non-BAM %.1f -> detectable rate ratio: rise x%.2f, fall x%.2f"%(scale,phi,A,Bc,math.exp(d),math.exp(-d)))
