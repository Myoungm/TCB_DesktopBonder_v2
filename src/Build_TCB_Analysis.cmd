@echo off
REM CAD(cadquery/OCP) 없이 실행: 계산서 - 전장 - 시나리오 검증 - 3D FEA
REM 3D 조립/렌더/도면 결과는 TCB_design 폴더에 이미 생성되어 있음
cd /d "%~dp0"
set PY="%~dp0..\work\cad-env\Scripts\python.exe"
%PY% tcb_calcs.py || goto err
%PY% tcb_electrical.py || goto err
%PY% tcb_simulator_v2.py --verify || goto err
echo 3D FEA (about 7 min)...
%PY% tcb_fea3d.py || goto err
echo DONE
pause
exit /b 0
:err
echo ERROR
pause
