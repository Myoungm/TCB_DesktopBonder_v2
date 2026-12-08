"""VTK 오프스크린 렌더러 (CadQuery 부품 dict → PNG). Windows cad-env의 VTK도 사용 가능."""
import numpy as np

def _polydata(shape, tol=0.3):
    import vtk
    vs, tris = shape.tessellate(tol, 0.3)
    pts = vtk.vtkPoints()
    for v in vs:
        pts.InsertNextPoint(*v.toTuple())
    cells = vtk.vtkCellArray()
    for t in tris:
        cells.InsertNextCell(3)
        for i in t:
            cells.InsertCellPoint(i)
    pd = vtk.vtkPolyData(); pd.SetPoints(pts); pd.SetPolys(cells)
    n = vtk.vtkPolyDataNormals(); n.SetInputData(pd); n.SetFeatureAngle(30); n.Update()
    return n.GetOutput()

def render_parts(parts, size=(1400, 1050), view='iso', highlight=None, zoom=1.0, focal=None):
    """parts: name -> dict(shape=cq.Workplane, color=(r,g,b)). 반환: HxWx3 uint8."""
    import vtk
    from vtk.util.numpy_support import vtk_to_numpy
    ren = vtk.vtkRenderer(); ren.SetBackground(1, 1, 1); ren.SetBackground2(0.86, 0.89, 0.93); ren.GradientBackgroundOn()
    win = vtk.vtkRenderWindow(); win.SetOffScreenRendering(1); win.AddRenderer(ren); win.SetSize(*size)
    win.SetMultiSamples(8)
    for name, p in parts.items():
        m = vtk.vtkPolyDataMapper(); m.SetInputData(_polydata(p['shape'].val()))
        a = vtk.vtkActor(); a.SetMapper(m)
        c = p['color']
        if highlight and name in highlight:
            c = highlight[name]
        a.GetProperty().SetColor(*c)
        a.GetProperty().SetAmbient(0.28); a.GetProperty().SetDiffuse(0.8); a.GetProperty().SetSpecular(0.15); a.GetProperty().SetSpecularPower(20)
        if p.get('opacity'):
            a.GetProperty().SetOpacity(p['opacity'])
        ren.AddActor(a)
        e = vtk.vtkFeatureEdges(); e.SetInputData(_polydata(p['shape'].val())); e.BoundaryEdgesOff(); e.FeatureEdgesOn(); e.SetFeatureAngle(40); e.ManifoldEdgesOff(); e.NonManifoldEdgesOff()
        em = vtk.vtkPolyDataMapper(); em.SetInputConnection(e.GetOutputPort()); em.ScalarVisibilityOff()
        ea = vtk.vtkActor(); ea.SetMapper(em); ea.GetProperty().SetColor(0.15, 0.15, 0.18); ea.GetProperty().SetLineWidth(1.0)
        ren.AddActor(ea)
    cam = ren.GetActiveCamera()
    fx, fy, fz = focal if focal else (0, 40, 180)
    dirs = {'iso': (-0.75, -1.25, 0.75), 'front': (0, -1, 0.12), 'side': (1, 0, 0.08), 'top': (0, -0.02, 1), 'iso_r': (0.9, -1.1, 0.6)}
    d = np.array(dirs[view], float); d /= np.linalg.norm(d)
    cam.SetFocalPoint(fx, fy, fz); cam.SetPosition(*(np.array([fx, fy, fz]) + d * 1600)); cam.SetViewUp(0, 0, 1)
    cam.SetViewAngle(30)
    ren.ResetCameraClippingRange()
    cam.Zoom(zoom)
    for pos, inten in (((0, 0, 1), 0.75), ((-0.6, 0.5, 1), 0.35), ((0.8, -0.3, 0.6), 0.25)):
        light = vtk.vtkLight(); light.SetLightTypeToCameraLight(); light.SetPosition(*pos); light.SetFocalPoint(0, 0, 0); light.SetIntensity(inten); ren.AddLight(light)
    win.Render()
    f = vtk.vtkWindowToImageFilter(); f.SetInput(win); f.ReadFrontBufferOff(); f.Update()
    img = f.GetOutput(); w, h, _ = img.GetDimensions()
    arr = vtk_to_numpy(img.GetPointData().GetScalars()).reshape(h, w, -1)[::-1, :, :3]
    return np.ascontiguousarray(arr)

def save_with_title(arr, path, title, note=None):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    names = {f.name for f in font_manager.fontManager.ttflist}
    plt.rcParams['font.family'] = [n for n in ('Malgun Gothic', 'Noto Sans CJK JP', 'DejaVu Sans') if n in names]
    h, w = arr.shape[:2]
    fig = plt.figure(figsize=(w / 150, h / 150 + 0.5), dpi=150)
    ax = fig.add_axes([0, 0.035, 1, 0.885]); ax.imshow(arr); ax.axis('off')
    fig.text(0.5, 0.96, title, ha='center', va='center', fontsize=13, weight='bold')
    if note:
        fig.text(0.01, 0.01, note, fontsize=8, color='#a33')
    fig.savefig(path); plt.close(fig)
