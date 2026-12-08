from pathlib import Path
import json,collections,csv
for p in (Path(__file__).resolve().parent/'models').glob('*/tree.json'):
 rows=json.loads(p.read_text(encoding='utf-8'));bom={}
 for r in rows:
  if r['children']:continue
  k=r['definition']
  if k not in bom:bom[k]={'definition':k,'name':r['name'],'quantity':0,'solids_per_occurrence':r['solids']}
  bom[k]['quantity']+=1
 with p.with_name('bom.csv').open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=['definition','name','quantity','solids_per_occurrence']);w.writeheader();w.writerows(bom.values())
 print(p.parent.name,'nodes',len(rows),'leaf',sum(x['quantity'] for x in bom.values()),'unique',len(bom))
 print(json.dumps(list(bom.values()),ensure_ascii=True))
