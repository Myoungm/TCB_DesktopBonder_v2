"""Interactive local STL viewer: left drag rotate, wheel zoom, middle drag pan."""
from pathlib import Path
import sys
import vtk_bootstrap
import vtk
p=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).parent/'models/model_03/assembly.stl'
from vtkmodules.vtkIOGeometry import vtkSTLReader
reader=vtkSTLReader();reader.SetFileName(str(p));reader.Update()
if reader.GetOutput().GetNumberOfPoints()==0:raise RuntimeError('Empty or missing STL: '+str(p))
mapper=vtk.vtkPolyDataMapper();mapper.SetInputConnection(reader.GetOutputPort())
actor=vtk.vtkActor();actor.SetMapper(mapper);actor.GetProperty().SetColor(0.3,0.6,0.8)
ren=vtk.vtkRenderer();ren.SetBackground(0.94,0.96,0.98);ren.AddActor(actor)
win=vtk.vtkRenderWindow();win.SetWindowName('CAD Preview - '+p.parent.name);win.SetSize(1200,900);win.AddRenderer(ren)
iren=vtk.vtkRenderWindowInteractor();iren.SetRenderWindow(win);iren.SetInteractorStyle(vtk.vtkInteractorStyleTrackballCamera())
cam=ren.GetActiveCamera();cam.SetPosition(1,-1,0.8);cam.SetViewUp(0,0,1);ren.ResetCamera();win.Render();iren.Initialize();iren.Start()
