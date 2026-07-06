# -*- coding: utf-8 -*-
import numpy as np
from scipy import stats, optimize

# ---------------- 基本参数(良田站) ----------------
F=44.5          # 流域面积 km2
L=15.4          # 主河长 km
J=0.0086        # 比降
m=0.7           # 汇流参数
n=0.6           # 暴雨参数(衰减指数)
mu=4.5          # 稳渗率 mm/h
X24=490.1       # X24h,0.01% (=1.1*X1日,0.01%=1.1*445.5, 表3-5修订版:各站Cs=3.5Cv适线均值)
X1day=445.5
LJ=L/J**(1.0/3) # L/J^(1/3)
print(f'L/J^(1/3)={LJ:.2f}')

# ---------------- 1. 各历时设计暴雨(点雨量, 暴雨公式) ----------------
# X_t = X24 * (t/24)^(1-n)
ts=[3,6,9,12,15,18,21,24]
Xt={t: X24*(t/24.0)**(1-n) for t in ts}
print('\n=== 各历时设计暴雨 X_t (mm) ===')
for t in ts: print(f'  t={t:2d}h: X_t={Xt[t]:.1f}')
# 每3h同频率净增量(最大历时差)
inc=[]
prev=0
for t in ts:
    inc.append(Xt[t]-prev); prev=Xt[t]
print('  各3h同频率增量:', ', '.join(f'{v:.1f}' for v in inc))
print('  合计=',sum(inc))

# ---------------- 2. 同频率缩放: 按典型雨(新干8.11,表八)时序排位 ----------------
# 典型雨新干过程(3h一段,表八): 21.6,43.5,60.0,12.1,9.1,41.6,0.7,16.4
typ=[21.6,43.5,60.0,12.1,9.1,41.6,0.7,16.4]
order=list(np.argsort(np.argsort([-v for v in typ])))  # rank of each position (0=largest)
inc_sorted=sorted(inc,reverse=True)  # 增量从大到小
design_series=[inc_sorted[r] for r in order]  # 把最大增量放到典型雨最大段位置
print('\n=== 同频率缩放-设计暴雨时程(3h) ===')
print('  典型雨新干:', typ)
print('  设计暴雨时程:', ', '.join(f'{v:.1f}' for v in design_series))
print('  合计=',sum(design_series))

# ---------------- 3. 产流扣损(初损+稳渗) ----------------
# 稀遇洪水简化模型: 稳渗mu, 初损I0(取一较小值; 设计取I0=0, 稀遇暴雨损失相对小)
I0=0.0
dt=3.0  # h
seg_infil=mu*dt  # 每3h稳渗可下渗量 = 13.5mm
R_up=[]; R_dn=[]
loss_left=I0
for x in design_series:
    xx=x
    if loss_left>0:
        take=min(loss_left,xx); xx-=take; loss_left-=take
    dn=min(xx,seg_infil)     # 地下(稳渗)净雨
    up=max(xx-seg_infil,0.0) # 地面净雨
    R_dn.append(dn); R_up.append(up)
Rs=sum(R_up); Rg=sum(R_dn)
print('\n=== 产流扣损(每3h) ===')
print('  地面净雨R上:', ', '.join(f'{v:.1f}' for v in R_up),' 合计Rs=%.1f'%Rs)
print('  地下净雨R下:', ', '.join(f'{v:.1f}' for v in R_dn),' 合计Rg=%.1f'%Rg)
print('  净雨总量R=%.1f mm, 径流系数=%.2f'%(Rs+Rg,(Rs+Rg)/X24))

# ---------------- 4a. 地面洪峰(推理公式,全面汇流) ----------------
# S雨力 = X24/24^(1-n)
Sp=X24/24**(1-n)
print(f'\n=== 地面汇流(推理公式,m={m}) ===\n  雨力S={Sp:.2f}')
def solve_Qm():
    Qm=500.0
    for _ in range(200):
        tau=0.278*L/(m*J**(1.0/3)*Qm**0.25)
        Qm_new=0.278*(Sp/tau**n - mu)*F
        if abs(Qm_new-Qm)<1e-4: Qm=Qm_new; break
        Qm=Qm_new
    tau=0.278*L/(m*J**(1.0/3)*Qm**0.25)
    return Qm,tau
Qms,tau=solve_Qm()
print(f'  地面洪峰Qs_m={Qms:.1f} m3/s, 汇流时间tau={tau:.2f} h')
tc=len([r for r in R_up if r>0])*dt
print(f'  地面净雨历时tc≈{tc:.0f} h (tc>=tau -> 全面汇流)')

# 地面过程线: 概化三角形(由洪峰Qs_m与地面洪量Ws确定底宽)
Ws=0.1*Rs*F*1e4  # m3 (Rs mm * F km2 *0.1 =万m3, *1e4=m3)
# 三角形: 面积=0.5*Qs_m*Tb(秒) => Tb
Tb_s=2*Ws/Qms
Tb_h=Tb_s/3600.0
tr=tau                # 涨洪历时≈tau
tf=Tb_h-tr           # 退洪历时
print(f'  地面洪量Ws={Ws/1e4:.1f}万m3, 过程线底宽Tb={Tb_h:.1f}h (涨{tr:.1f}h/退{tf:.1f}h)')

# ---------------- 4b. 地下汇流(三角形) ----------------
# Ts地面出流底宽~Tb_h; Tg=2*Ts? 指示书: Tg=2*Ts. 简化取地下底宽 Tg=2*Tb_h
Ts=Tb_h
Tg=2*Ts
Wg=0.1*Rg*F*1e4
Qgm=2*Wg/(Tg*3600.0)
print(f'\n=== 地下汇流(三角形) ===\n  地下洪量Wg={Wg/1e4:.1f}万m3, 地下底宽Tg={Tg:.1f}h, 地下洪峰Qgm={Qgm:.1f} m3/s')

# ---------------- 4c. 设计洪水过程线(地面三角形+地下三角形 叠加, 3h步长) ----------------
def tri(t,tp,tb,qp):
    if t<=0 or t>=tb: return 0.0
    if t<=tp: return qp*t/tp
    return qp*(tb-t)/(tb-tp)
# 地面三角形: 峰现tr, 底Tb_h; 地下三角形: 峰现Tg/2, 底Tg (与地面同起点)
times=np.arange(0,max(Tb_h,Tg)+3,3)
Qs=[tri(t,tr,Tb_h,Qms) for t in times]
Qg=[tri(t,Tg/2,Tg,Qgm) for t in times]
Qt=[a+b for a,b in zip(Qs,Qg)]
Qm_total=max(Qt)
tpeak=times[int(np.argmax(Qt))]
print('\n=== 设计洪水过程线 Q(t) (m3/s) ===')
print('  t(h)  Qs    Qg    Q合计')
for t,qs,qg,q in zip(times,Qs,Qg,Qt):
    print(f'  {t:4.0f}  {qs:6.1f} {qg:6.1f} {q:7.1f}')
print(f'\n  ★设计洪峰 Qm(0.01%)={Qm_total:.0f} m3/s, 峰现时间约 t={tpeak:.0f}h')
Wtot=(Ws+Wg)/1e4
print(f'  设计洪水总量 W={Wtot:.1f}万m3')
