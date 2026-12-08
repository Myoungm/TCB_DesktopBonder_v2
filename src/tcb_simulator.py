"""Educational TCB mock demonstrator; no hardware outputs. python tcb_simulator.py --verify"""
from pathlib import Path
import sys, json, math, os
import numpy as np
import cv2

ROOT = Path(__file__).resolve().parent / 'TCB_simulation'
os.environ.setdefault('MPLCONFIGDIR', str(ROOT / '.mplconfig'))
DT = .01

class PID:
    def __init__(self, kp, ki, kd, low, high):
        self.kp, self.ki, self.kd, self.low, self.high = kp, ki, kd, low, high
        self.integral = 0.
        self.previous = None

    def step(self, target, measured):
        error = target - measured
        derivative = 0 if self.previous is None else -(measured-self.previous)/DT
        candidate = self.integral + error*DT
        raw = self.kp*error + self.ki*candidate + self.kd*derivative
        if self.low < raw < self.high or (raw >= self.high and error < 0) or (raw <= self.low and error > 0):
            self.integral = candidate
        self.previous = measured
        return float(np.clip(self.kp*error+self.ki*self.integral+self.kd*derivative, self.low, self.high))

def vision(offset=(4., -3.), angle_deg=.7):
    """NCC localization + subpixel peak fit on two synthetic fiducials; independent affine fit."""
    rng = np.random.default_rng(41)
    reference = np.array([[150.,180.],[450.,180.]])
    theta = np.deg2rad(angle_deg)
    rotation = np.array([[np.cos(theta),-np.sin(theta)],[np.sin(theta),np.cos(theta)]])
    positions = (reference-[300,180]) @ rotation.T + [300,180] + offset
    patch = np.zeros((31,31),np.uint8)
    cv2.circle(patch,(15,15),9,230,2)
    cv2.line(patch,(10,15),(20,15),180,2)
    cv2.line(patch,(15,10),(15,20),180,2)
    canvas = np.zeros((360,600),np.float32)
    for p in positions:
        placed = cv2.warpAffine(patch,np.array([[1,0,p[0]-15],[0,1,p[1]-15]],np.float32),(600,360))
        canvas += placed
    canvas = np.clip(canvas+rng.normal(0,2,canvas.shape),0,255).astype(np.uint8)
    found, scores = [], []
    for x,y in reference:
        x0,y0=int(x-50),int(y-50)
        match=cv2.matchTemplate(canvas[y0:y0+100,x0:x0+100],patch,cv2.TM_CCOEFF_NORMED)
        _,score,_,(ix,iy)=cv2.minMaxLoc(match)
        def peak(a,b,c):
            den=a-2*b+c
            return float(np.clip(.5*(a-c)/den,-.5,.5)) if abs(den)>1e-9 else 0.
        dx=peak(match[iy,ix-1],match[iy,ix],match[iy,ix+1]) if 0<ix<match.shape[1]-1 else 0
        dy=peak(match[iy-1,ix],match[iy,ix],match[iy+1,ix]) if 0<iy<match.shape[0]-1 else 0
        found.append([x0+ix+15+dx,y0+iy+15+dy]); scores.append(score)
    found=np.array(found)
    # Six non-collinear calibration samples. mm = A @ [pixel_x,pixel_y,1].
    calibration_px=np.array([[80,60],[300,60],[520,60],[80,300],[300,300],[520,300]],float)
    truth=np.array([[.002,.00002,-.6],[-.00001,.002,-.36]])
    calibration_mm=np.c_[calibration_px,np.ones(6)]@truth.T
    affine=np.linalg.lstsq(np.c_[calibration_px,np.ones(6)],calibration_mm,rcond=None)[0].T
    delta=found.mean(0)-reference.mean(0)
    angle=float(np.rad2deg(np.arctan2(*(found[1]-found[0])[::-1])))
    error_um=affine[:,:2]@delta*1000
    overlay=cv2.cvtColor(canvas,cv2.COLOR_GRAY2RGB)
    for p,q in zip(reference,found):
        cv2.drawMarker(overlay,tuple(p.astype(int)),(70,210,100),cv2.MARKER_CROSS,28,1)
        cv2.circle(overlay,tuple(np.rint(q).astype(int)),18,(255,180,50),1)
    cv2.putText(overlay,f'dX={error_um[0]:+.2f} um dY={error_um[1]:+.2f} um dTheta={angle:+.3f} deg',(12,30),cv2.FONT_HERSHEY_SIMPLEX,.55,(255,255,255),1)
    return dict(image=overlay,error_um=error_um.tolist(),angle_deg=angle,ncc=scores,affine_mm_per_pixel=affine.tolist(),found=found.tolist())

class Plant:
    def __init__(self, temperature=400., force=50., dwell=5.):
        self.targets=(temperature,force,dwell)
        self.t=0.; self.T=25.; self.F=0.; self.z=12.; self.heater=0.
        self.state='READY'; self.elapsed=0.; self.hold=0.; self.rows=[]
        self.temp_pid=PID(15.,.3,3.,0,200)
        self.force_pid=PID(2.,8.,.01,0,60)
        self.offset=np.array([4.,-3.]); self.angle=.7
        self.temp_sp=25.; self.force_sp=0.; self.abort=False

    def transition(self,state):
        self.state=state; self.elapsed=0.; self.hold=0.

    def step(self):
        self.t+=DT; self.elapsed+=DT
        goalT,goalF,dwell=self.targets
        if self.state=='READY': self.transition('PICKUP')
        if self.state=='PICKUP' and self.elapsed>=1: self.transition('ALIGN')
        if self.state=='ALIGN':
            # Mock alignment actuator; vision is sampled by the controller at 10 Hz.
            if round(self.t/DT)%10==0:
                v=vision(self.offset,self.angle)
                measured=np.linalg.solve(np.array(v['affine_mm_per_pixel'])[:,:2],np.array(v['error_um'])/1000)
                self.offset-=.65*measured; self.angle-=.65*v['angle_deg']
                if max(abs(np.array(v['error_um'])))<1 and abs(v['angle_deg'])<.02:
                    self.transition('APPROACH')
            if self.elapsed>8: self.transition('FAULT'); self.abort=True
        if self.state=='APPROACH':
            self.z=max(0,self.z-4*DT)
            if self.z<=0: self.transition('LOAD')
        if self.state in ('LOAD','HEAT','HOLD','COOL'):
            self.force_sp=min(goalF,self.force_sp+15*DT)
        else: self.force_sp=0.
        command=self.force_pid.step(self.force_sp,self.F) if self.force_sp>0 else 0.
        self.F+=DT*(command-self.F)/.12
        if self.state=='LOAD' and abs(self.F-goalF)<.25 and self.elapsed>1:
            self.transition('HEAT')
        if self.state in ('HEAT','HOLD'):
            self.temp_sp=min(goalT,self.temp_sp+15*DT)
            self.heater=self.temp_pid.step(self.temp_sp,self.T)
        else: self.heater=0.
        cooling=.12 if self.state not in ('COOL','FAULT') else .8
        # Lumped thermal model: 8 J/K, heater 0..200 W, loss W/K; ambient 25 C.
        self.T+=DT*(self.heater-cooling*(self.T-25))/8
        if self.state=='HEAT' and self.temp_sp>=goalT and abs(self.T-goalT)<1:
            self.hold+=DT
            if self.hold>=1: self.transition('HOLD')
        if self.state=='HOLD' and self.elapsed>=dwell: self.transition('COOL')
        if self.state=='COOL' and self.T<60: self.transition('RELEASE')
        if self.state=='RELEASE':
            self.z=min(12,self.z+4*DT)
            if self.z>=12 and self.F<.1: self.transition('DONE')
        if self.T>420 or self.F>55 or self.t>150:
            self.heater=0.; self.abort=True; self.transition('FAULT')
        self.rows.append([self.t,self.T,self.temp_sp,self.F,self.force_sp,self.heater,self.z,self.state])

def save_run(plant):
    import csv
    ROOT.mkdir(exist_ok=True)
    with (ROOT/'latest_run.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f); w.writerow(['time_s','temperature_C','temperature_setpoint_C','force_N','force_setpoint_N','heater_W','head_gap_mm','state']); w.writerows(plant.rows)

def verify():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    ROOT.mkdir(exist_ok=True)
    v=vision(); cv2.imwrite(str(ROOT/'vision_preview.png'),cv2.cvtColor(v.pop('image'),cv2.COLOR_RGB2BGR))
    assert min(v['ncc'])>.8
    assert abs(v['angle_deg']-.7)<.05
    p=Plant()
    while p.state not in ('DONE','FAULT'): p.step()
    assert p.state=='DONE',p.state
    assert max(r[1] for r in p.rows)<410
    assert max(r[3] for r in p.rows)<52
    states=list(dict.fromkeys(r[-1] for r in p.rows))
    assert all(x in states for x in ['ALIGN','APPROACH','LOAD','HEAT','HOLD','COOL','RELEASE','DONE'])
    save_run(p)
    a=np.array([r[:7] for r in p.rows]); fig,ax=plt.subplots(2,1,figsize=(10,6),sharex=True)
    for axis,cols,label in [(ax[0],(1,2),'Temperature (C)'),(ax[1],(3,4),'Force (N)')]:
        axis.plot(a[:,0],a[:,cols[0]],label='mock plant'); axis.plot(a[:,0],a[:,cols[1]],'--',label='setpoint'); axis.set_ylabel(label); axis.grid(alpha=.2); axis.legend()
    ax[1].set_xlabel('Simulation time (s), dt = 0.01 s'); fig.suptitle('Educational TCB - assumed plant, NOT hardware validation'); fig.tight_layout(); fig.savefig(ROOT/'control_preview.png',dpi=140); plt.close(fig)
    result=dict(state=p.state,duration_s=p.t,peak_C=float(a[:,1].max()),peak_N=float(a[:,3].max()),states=states,vision=v,assumptions='Mock plant, synthetic calibration, 10 ms numerical step; no real-time/hardware precision claim')
    (ROOT/'verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))

def gui(smoke=False):
    from PyQt5 import QtCore, QtGui, QtWidgets
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg
    app=QtWidgets.QApplication(sys.argv)
    font_path=Path('C:/Windows/Fonts/malgun.ttf')
    if font_path.exists():
        font_id=QtGui.QFontDatabase.addApplicationFont(str(font_path))
        families=QtGui.QFontDatabase.applicationFontFamilies(font_id)
        if families: app.setFont(QtGui.QFont(families[0],10))
    class Window(QtWidgets.QWidget):
        def __init__(self):
            super().__init__(); self.setWindowTitle('교육용 TCB | 가상 공정·비전·PID'); self.resize(1180,850)
            self.p=Plant(); self.running=False
            layout=QtWidgets.QVBoxLayout(self)
            layout.addWidget(QtWidgets.QLabel('모의 데이터 / 실제 하드웨어 연결 없음 | 계산 10 ms, 화면 갱신 50 ms | 600×600 mm 설계 목표'))
            controls=QtWidgets.QHBoxLayout(); layout.addLayout(controls)
            self.settings=[]
            for label,lo,hi,value in [('히터 °C',60,400,400),('하중 N',1,50,50),('유지 s',1,30,5),('배속',1,10,5)]:
                controls.addWidget(QtWidgets.QLabel(label)); spin=QtWidgets.QDoubleSpinBox(); spin.setRange(lo,hi); spin.setValue(value); controls.addWidget(spin); self.settings.append(spin)
            for title,handler in [('새 공정 시작',self.start),('일시정지/재개',self.pause),('모의 정지',self.stop),('로그 저장',lambda:save_run(self.p))]:
                b=QtWidgets.QPushButton(title); b.clicked.connect(handler); controls.addWidget(b)
            self.status=QtWidgets.QLabel(); layout.addWidget(self.status)
            row=QtWidgets.QHBoxLayout(); layout.addLayout(row)
            self.view=QtWidgets.QLabel(); row.addWidget(self.view)
            self.info=QtWidgets.QLabel(); self.info.setWordWrap(True); row.addWidget(self.info)
            self.fig=Figure(figsize=(10,4)); self.canvas=FigureCanvasQTAgg(self.fig); layout.addWidget(self.canvas)
            self.axes=self.fig.subplots(2,1,sharex=True)
            self.timer=QtCore.QTimer(self); self.timer.timeout.connect(self.tick); self.timer.start(50)
            self.refresh()
        def start(self):
            self.p=Plant(*(s.value() for s in self.settings[:3])); self.running=True
            for s in self.settings[:3]: s.setEnabled(False)
        def pause(self):
            if self.p.state not in ('DONE','FAULT'): self.running=not self.running
        def stop(self):
            self.p.abort=True; self.p.transition('FAULT'); self.p.heater=0.; self.p.force_sp=0.; self.running=False; self.refresh()
        def tick(self):
            if self.running:
                for _ in range(round(5*self.settings[3].value())):
                    self.p.step()
                    if self.p.state in ('DONE','FAULT'):
                        self.running=False; save_run(self.p)
                        for s in self.settings[:3]: s.setEnabled(True)
                        break
                self.refresh()
        def refresh(self):
            p=self.p; self.status.setText(f'{p.state} | t={p.t:.2f} s | 헤드 간격 {p.z:.2f} mm | T={p.T:.1f} °C | F={p.F:.2f} N | 히터={p.heater:.1f} W')
            v=vision(p.offset,p.angle); im=v['image']; q=QtGui.QImage(im.data,600,360,im.strides[0],QtGui.QImage.Format_RGB888).copy()
            display=QtGui.QPixmap(600,470); display.fill(QtGui.QColor('#111827'))
            painter=QtGui.QPainter(display); painter.drawImage(0,0,q)
            painter.setPen(QtGui.QColor('white')); painter.drawText(15,385,'Z head schematic (not CAD) | gap %.2f mm'%p.z)
            painter.fillRect(240,445,120,12,QtGui.QColor('#94a3b8'))
            painter.fillRect(277,410-int(p.z*2),46,24,QtGui.QColor('#fb923c' if p.heater>0 else '#38bdf8'))
            painter.end(); self.view.setPixmap(display)
            self.info.setText('초록: 기판 목표 / 주황: 검출 피듀셜\nNCC: '+str(np.round(v['ncc'],3))+'\n\n픽셀→mm 아핀 행렬 (합성 캘리브레이션)\n'+str(np.array(v['affine_mm_per_pixel']))+'\n\n하중은 힘[N]이며 압력은 면적이 있어야 계산됩니다.\n합성 영상의 정합 결과는 실제 ±1 μm 성능 증거가 아닙니다.\n\n공정: 픽업 → 정렬 → 접근 → 하중 → 가열 → 유지 → 냉각 → 해제')
            if p.rows:
                a=np.array([r[:7] for r in p.rows[::10]])
                for ax,cols,label in [(self.axes[0],(1,2),'Temperature C'),(self.axes[1],(3,4),'Force N')]:
                    ax.clear(); ax.plot(a[:,0],a[:,cols[0]]); ax.plot(a[:,0],a[:,cols[1]],'--'); ax.set_ylabel(label); ax.grid(alpha=.2)
                self.axes[1].set_xlabel('Simulation time (s)'); self.fig.tight_layout(); self.canvas.draw_idle()
    w=Window(); w.show()
    if smoke:
        w.start()
        def capture():
            ROOT.mkdir(exist_ok=True); w.grab().save(str(ROOT/'gui_preview.png')); app.quit()
        QtCore.QTimer.singleShot(1500,capture)
    app.exec_()

if __name__=='__main__':
    if '--verify' in sys.argv: verify()
    else: gui('--smoke' in sys.argv)
