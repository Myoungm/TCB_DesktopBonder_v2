"""Load actual VTK modules needed for CAD, excluding unrelated optional readers.
OCP's convenience wrapper imports vtk (all optional readers by default).
This local namespace avoids that eager all-module import on this Windows runtime.
"""
import sys,types,importlib
vtk=types.ModuleType('vtk')
for name in ('vtkCommonCore','vtkCommonDataModel','vtkCommonMath','vtkCommonTransforms','vtkFiltersCore','vtkRenderingCore','vtkRenderingOpenGL2','vtkIOImage','vtkIOXML','vtkIOExport','vtkInteractionStyle'):
 module=importlib.import_module('vtkmodules.'+name)
 for key in dir(module):
  if key.startswith('vtk'):setattr(vtk,key,getattr(module,key))
sys.modules['vtk']=vtk
