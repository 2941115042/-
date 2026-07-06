import xlrd, numpy as np
from scipy import stats, optimize

XLS='/home/ubuntu/.cursor/projects/workspace/uploads/____1__61bb.xls'
b=xlrd.open_workbook(XLS)

def p3_quantile(mean,cv,cs,P):
    if cs<=1e-6: cs=1e-6
    sigma=mean*cv; alpha=4.0/cs**2; beta=sigma*cs/2.0; a0=mean-2.0*sigma/cs
    return a0+stats.gamma.ppf(1-np.asarray(P), a=alpha, scale=beta)

def read_series(sheet):
    s=b.sheet_by_name(sheet)
    vals=[]; freqs=[]
    for r in range(1,s.nrows):
        v=s.cell_value(r,2); f=s.cell_value(r,3)
        if isinstance(v,(int,float)) and v!='':
            vals.append(float(v)); freqs.append(float(f)/100.0)
    return np.array(vals), np.array(freqs)

# ---- per-station moment params on the 适线 series (含特大值处理: 特大值单独排位, 一般值连序) ----
# Here we treat the 适线数据 series directly (as student prepared) and do least-squares 适线.
print('==== 各站 P-III 适线 (基于表九系列, 最小二乘拟合经验点) ====')
station_params={}
for nm in ['吉安','峡江','桑庄','寨头']:
    vals,freqs=read_series(nm+'适线数据')
    mean0=vals.mean(); cv0=vals.std(ddof=1)/mean0
    def obj(p):
        ex,cv,cs=p
        if cv<=0 or cs<=0: return 1e9
        pred=p3_quantile(ex,cv,cs,freqs)
        return np.sum((pred-vals)**2)
    res=optimize.minimize(obj,[mean0,cv0,3.5*cv0],method='Nelder-Mead',
                          options={'xatol':1e-4,'fatol':1e-4,'maxiter':20000})
    ex,cv,cs=res.x
    station_params[nm]=(ex,cv,cs)
    x001=p3_quantile(ex,cv,cs,0.0001)
    print(f'{nm}: n={len(vals)} EX={ex:.1f} Cv={cv:.3f} Cs={cs:.3f}(Cs/Cv={cs/cv:.2f}) | X1日,0.01%={float(x001):.1f}mm')

# ---- 四站均值法: 读取 均值 sheet 平均列, 拟合 P-III ----
print('\n==== 四站均值法: 拟合 均值sheet 平均列 ====')
s=b.sheet_by_name('均值')
Pm=[]; avg=[]
for r in range(1,s.nrows):
    p=s.cell_value(r,0); a=s.cell_value(r,5)
    if isinstance(p,(int,float)) and isinstance(a,(int,float)) and a!='':
        Pm.append(float(p)/100.0); avg.append(float(a))
Pm=np.array(Pm); avg=np.array(avg)
print('给定点(P%,平均mm):', ', '.join(f'{p*100:g}:{a:.0f}' for p,a in zip(Pm,avg)))

mean0=np.average(avg); 
def obj2(p):
    ex,cv,cs=p
    if cv<=0 or cs<=0: return 1e12
    pred=p3_quantile(ex,cv,cs,Pm)
    return np.sum((pred-avg)**2)
best=None
for ex0 in [90,100,110]:
    for cvr in [0.3,0.4,0.5]:
        for csr in [3.0,3.5,4.0]:
            r=optimize.minimize(obj2,[ex0,cvr,cvr*csr],method='Nelder-Mead',
                                options={'xatol':1e-5,'fatol':1e-5,'maxiter':40000})
            if best is None or r.fun<best.fun: best=r
ex,cv,cs=best.x
print(f'拟合结果: EX={ex:.1f}mm, Cv={cv:.3f}, Cs={cs:.3f} (Cs/Cv={cs/cv:.2f}), RMSE={np.sqrt(best.fun/len(avg)):.2f}mm')
for P,lab in [(0.01,'1%'),(0.001,'0.1%'),(0.0001,'0.01%')]:
    x=float(p3_quantile(ex,cv,cs,P))
    print(f'  X1日,P={lab}: {x:.1f}mm  -> X24h=1.1X1日={1.1*x:.1f}mm')

# Also try Cs/Cv fixed = 3.5 (common) and match EX,Cv only
def obj3(p):
    ex,cv=p
    if cv<=0: return 1e12
    return np.sum((p3_quantile(ex,cv,3.5*cv,Pm)-avg)**2)
r=optimize.minimize(obj3,[100,0.4],method='Nelder-Mead')
ex2,cv2=r.x
x=float(p3_quantile(ex2,cv2,3.5*cv2,0.0001))
print(f'\n[Cs=3.5Cv约束] EX={ex2:.1f} Cv={cv2:.3f} Cs={3.5*cv2:.3f} -> X1日,0.01%={x:.1f}mm, X24h={1.1*x:.1f}mm')
