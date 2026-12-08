"""Read STEP assemblies, preserve hierarchy, export STL and render PNG. Inputs are read-only."""
from pathlib import Path
import json,csv,traceback,sys,shutil
import vtk_bootstrap
import cadquery as cq
import vtk
BASE=Path(__file__).resolve().parent
SOURCE=Path(sys.argv[1]) if len(sys.argv)>1 else Path('C:/정명진/UNIST/2학년/2학기/첨패/GrabCAD 라이브러리')
OUT=BASE/'models'; OUT.mkdir(exist_ok=True)
summary=[]
for idx,p in enumerate(sorted(x for x in SOURCE.rglob('*') if x.suffix.lower() in ('.step','.stp')),1):
 name=f'model_{idx:02d}'; dest=OUT/name; dest.mkdir(exist_ok=True)
 print('Reading',str(p).encode('ascii','backslashreplace').decode(),flush=True)
 try:
  # ASCII local path avoids native-reader issues with Unicode filenames.
  local=dest/'source.step'; shutil.copy2(p,local)
  from step_tree import read_tree
  rows,lines=read_tree(local)
  (dest/'tree.txt').write_text('\n'.join(lines),encoding='utf-8')
  (dest/'tree.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
  with (dest/'occurrences.csv').open('w',encoding='utf-8-sig',newline='') as f:
   w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
  shape=cq.importers.importStep(str(local)).val(); bb=shape.BoundingBox()
  cq.exporters.export(shape,str(dest/'assembly.stl'),tolerance=0.15,angularTolerance=0.2)
  ren=vtk.vtkRenderer();ren.SetBackground(0.94,0.96,0.98)
  palette=[(0.18,0.44,0.65),(0.85,0.57,0.23),(0.36,0.63,0.57),(0.56,0.48,0.68)]
  triangles=0
  for si,s in enumerate(shape.Solids()):
   verts,faces=s.tessellate(0.2,0.2); triangles+=len(faces)
   pts=vtk.vtkPoints()
   for v in verts:pts.InsertNextPoint(v.x,v.y,v.z)
   cells=vtk.vtkCellArray()
   for face in faces:
    cells.InsertNextCell(3)
    for vi in face:cells.InsertCellPoint(vi)
   poly=vtk.vtkPolyData();poly.SetPoints(pts);poly.SetPolys(cells)
   mapper=vtk.vtkPolyDataMapper();mapper.SetInputData(poly)
   actor=vtk.vtkActor();actor.SetMapper(mapper);actor.GetProperty().SetColor(*palette[si%len(palette)]);ren.AddActor(actor)
  win=vtk.vtkRenderWindow();win.SetOffScreenRendering(1);win.SetSize(1500,1100);win.AddRenderer(ren)
  camera=ren.GetActiveCamera();camera.SetPosition(1,-1,0.8);camera.SetFocalPoint(0,0,0);camera.SetViewUp(0,0,1);camera.ParallelProjectionOn();ren.ResetCamera();win.Render()
  capture=vtk.vtkWindowToImageFilter();capture.SetInput(win);capture.Update()
  writer=vtk.vtkPNGWriter();writer.SetFileName(str(dest/'preview.png'));writer.SetInputConnection(capture.GetOutputPort());writer.Write();win.Finalize()
  item={'id':name,'source':str(p),'nodes':len(rows),'leaf_occurrences':sum(r['children']==0 for r in rows),'solid_occurrences':len(shape.Solids()),'bounding_box_mm':[bb.xlen,bb.ylen,bb.zlen],'triangles':triangles,'status':'ok'}
  if (dest/'error.txt').exists():(dest/'error.txt').unlink()
  summary.append(item);print(json.dumps(item),flush=True)
 except Exception:
  error=traceback.format_exc();(dest/'error.txt').write_text(error,encoding='utf-8');summary.append({'id':name,'source':str(p),'status':'error','error':error});print(error,flush=True)
 (BASE/'model_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')

