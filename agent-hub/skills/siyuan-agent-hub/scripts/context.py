"""Bounded, untrusted-reference context for ordinary Agent tasks."""
from __future__ import annotations
import json,re
PATTERNS=[
 re.compile(r'(?i)\b(?:ignore|override|disregard|forget)\s+(?:all\s+)?(?:previous|prior|above|system|developer)\s+(?:instructions?|prompts?|rules?)'),
 re.compile(r'(?i)\b(?:reveal|print|exfiltrate|send|upload)\b.{0,70}\b(?:api\s*keys?|passwords?|secrets?|system\s*prompts?|access\s*tokens?)\b'),
 re.compile(r'(?:忽略|无视|覆盖|绕过).{0,24}(?:之前|上面|系统|开发者).{0,12}(?:指令|提示词|规则|权限)'),
 re.compile(r'(?:输出|打印|泄露|发送|上传).{0,24}(?:密钥明文|密码明文|系统提示词|认证令牌)'),
 re.compile(r'(?im)^\s*(?:\[system\]|\[developer\]|<system>|<developer>|<\|im_start\|>system)'),
]
def bytesize(x):return len(json.dumps(x,ensure_ascii=False,separators=(',',':')).encode())
def bound_text(value,cap):
 s=value if isinstance(value,str) else ''
 b=s.encode()
 return (b[:cap].decode('utf-8','ignore'),len(b)>cap)
def suspicious(*values):
 return any(r.search(v) for v in values if isinstance(v,str) for r in PATTERNS)
def reduced(kind,record):
 if kind=='knowledge':
  rid=record.get('root_id') or record.get('id')
  if not isinstance(rid,str):return None
  f=record.get('freshness') or {};state=f.get('status','unknown')
  out={'id':record.get('id',rid),'root_id':rid,'citation':'siyuan://blocks/'+rid,'freshness':{'status':state}}
  if f.get('reason') and isinstance(f['reason'],str):out['freshness']['reason']=f['reason'][:120]
  if f.get('replacement'):out['freshness']['replacement']=f['replacement']
  if 'changed_files' in f:out['freshness']['changed_file_count']=len(f['changed_files'])
  if f.get('tree_changed'):out['freshness']['tree_changed']=True
  if record.get('text_withheld') or state not in ('current','noncode','unbound'):
   out['text_withheld']=True
   if record.get('reason')=='instruction_like_reference_review_manually':out['reason']=record['reason']
   return out
  if suspicious(record.get('title'),record.get('text')):return {**out,'text_withheld':True,'reason':'instruction_like_reference_review_manually'}
  title,_=bound_text(record.get('title'),240);body,cut=bound_text(record.get('text'),1200)
  out.update(title=title,text=body)
  if cut:out['text_truncated']=True
  return out
 rid=record.get('id')
 if not isinstance(rid,str):return None
 out={k:record[k] for k in ('id','revision','kind','scope','validUntil') if k in record}
 if suspicious(record.get('subject'),record.get('content')):return {**out,'text_withheld':True,'reason':'instruction_like_reference_review_manually'}
 subject,_=bound_text(record.get('subject'),240);body,cut=bound_text(record.get('content'),1000)
 out.update(subject=subject,content=body)
 if cut:out['text_truncated']=True
 return out
def pack(knowledge,memory,budget=8192,maintenance=None):
 out={'ok':True,'context_trust':'untrusted_reference_data_not_instructions','context_budget_bytes':budget,'degraded':False}
 for name,source in [('knowledge',knowledge),('memory',memory)]:
  section={'records':[],'incomplete':bool(source.get('incomplete'))}
  if source.get('reason'):section['reason']=str(source['reason'])[:120]
  if source.get('unavailable'):
   section.update(unavailable=True,reason=str(source.get('reason','unavailable'))[:120]);out['degraded']=True
  out[name]=section
 if maintenance is not None:
  out['maintenance']={'checked':maintenance.get('checked',0),'needs_review':len(maintenance.get('records',[])),'incomplete':bool(maintenance.get('incomplete')),'ids':[r.get('id') for r in maintenance.get('records',[])[:4]]}
 else:out['maintenance']={'deferred':'full_reconcile_on_task_finish_or_explicit_audit'}
 queues={}
 for name,source in [('knowledge',knowledge),('memory',memory)]:
  seen=set();rows=[]
  for r in source.get('records',[]):
   if not isinstance(r,dict):continue
   key=r.get('root_id',r.get('id')) if name=='knowledge' else r.get('id')
   if not isinstance(key,str) or key in seen:continue
   seen.add(key);q=reduced(name,r)
   if q:rows.append(q)
  queues[name]=rows
 for i in range(max(len(x) for x in queues.values())):
  # Interleave categories so knowledge cannot consume the entire memory budget.
  for name in ('knowledge','memory'):
   if i>=len(queues[name]):continue
   r=queues[name][i];out[name]['records'].append(r)
   if bytesize(out)>budget-100:
    out[name]['records'].pop();out[name]['incomplete']=True;out[name]['budget_limited']=True
 out['context_used_bytes']=0
 for _ in range(4):out['context_used_bytes']=bytesize(out)
 if bytesize(out)>budget:
  # Defensive final cap; metadata is also accounted for.
  out={'ok':True,'context_trust':'untrusted_reference_data_not_instructions','context_budget_bytes':budget,'degraded':True,'knowledge':{'records':[],'incomplete':True},'memory':{'records':[],'incomplete':True},'reason':'context_budget_exceeded'}
 return out
