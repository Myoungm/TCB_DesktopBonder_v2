from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.TDocStd import TDocStd_Document
from OCP.TCollection import TCollection_ExtendedString, TCollection_AsciiString
from OCP.XCAFDoc import XCAFDoc_DocumentTool
from OCP.TDF import TDF_LabelSequence,TDF_Label,TDF_Tool
from OCP.TDataStd import TDataStd_Name
from OCP.IFSelect import IFSelect_RetDone

def read_tree(path):
 doc=TDocStd_Document(TCollection_ExtendedString('CAD'))
 reader=STEPCAFControl_Reader();reader.SetNameMode(True)
 if reader.ReadFile(str(path))!=IFSelect_RetDone:raise RuntimeError('STEP ReadFile failed')
 if not reader.Transfer(doc):raise RuntimeError('STEP Transfer failed')
 tool=XCAFDoc_DocumentTool.ShapeTool_s(doc.Main());roots=TDF_LabelSequence();tool.GetFreeShapes(roots)
 rows=[];lines=[]
 def entry(label):
  s=TCollection_AsciiString();TDF_Tool.Entry_s(label,s);return s.ToCString()
 def title(label):
  attr=TDataStd_Name()
  return attr.Get().ToExtString() if label.FindAttribute(TDataStd_Name.GetID_s(),attr) else entry(label)
 def walk(label,parent='',depth=0,ancestors=()):
  definition=label
  if tool.IsReference_s(label):
   definition=TDF_Label();tool.GetReferredShape_s(label,definition)
  did=entry(definition)
  if did in ancestors:raise RuntimeError('Cycle in assembly labels')
  seq=TDF_LabelSequence();tool.GetComponents_s(definition,seq,False)
  key=parent+'/'+entry(label);name=title(definition)
  shape=tool.GetShape_s(definition)
  import cadquery as cq
  solids=len(cq.Shape.cast(shape).Solids()) if not shape.IsNull() and seq.Length()==0 else 0
  rows.append({'path':key,'name':name,'parent':parent,'depth':depth,'definition':did,'children':seq.Length(),'solids':solids})
  lines.append('  '*depth+name+f' [definition={did}, children={seq.Length()}, solids={solids}]')
  for i in range(1,seq.Length()+1):walk(seq.Value(i),key,depth+1,ancestors+(did,))
 for i in range(1,roots.Length()+1):walk(roots.Value(i))
 return rows,lines
