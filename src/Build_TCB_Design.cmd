@echo off
REM Rebuild: 3D assembly (STEP, renders, BOM, interference) - calcs - 2D drawings - electrical - simulator verification - 3D FEA
cd /d "%~dp0"
set PY="%~dp0..\work\cad-env\Scripts\python.exe"
%PY% tcb_cad.py || goto err
%PY% tcb_calcs.py || goto err
%PY% tcb_drawings.py || goto err
%PY% tcb_electrical.py || goto err
%PY% tcb_simulator_v2.py --verify || goto err
echo 3D FEA (about 7 min, needs scikit-fem)...
%PY% tcb_fea3d.py || goto err
echo DONE
pause
exit /b 0
:err
echo ERROR
pause
