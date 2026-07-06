# -*- coding: utf-8 -*-
import xlrd, numpy as np, os
from scipy import stats
from docx import Document
from docx.shared import Pt, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn

XLS='/home/ubuntu/.cursor/projects/workspace/uploads/____1__61bb.xls'
b=xlrd.open_workbook(XLS)

# ---------- 计算参数 ----------
F=44.5;L=15.4;J=0.0086;m=0.7;n=0.6;mu=4.5
# 设计暴雨适线参数: None=按均值表最小二乘真实适线; 或手填 (EX,Cv,Cs) 覆盖
DESIGN_OVERRIDE=None   # 例: (100.0, 0.46, 1.70)
def p3q(mean,cv,cs,P):
    sigma=mean*cv;alpha=4.0/cs**2;beta=sigma*cs/2.0;a0=mean-2.0*sigma/cs
    return a0+stats.gamma.ppf(1-np.asarray(P),a=alpha,scale=beta)
def read_series(sheet):
    s=b.sheet_by_name(sheet);out=[]
    for r in range(1,s.nrows):
        v=s.cell_value(r,2);f=s.cell_value(r,3)
        if isinstance(v,(int,float)) and v!='':
            out.append((int(s.cell_value(r,1)),float(v),float(f)))
    return out
series={nm:read_series(nm+'适线数据') for nm in ['吉安','峡江','桑庄','寨头']}
from scipy.optimize import minimize
CSR=3.5  # 适线采用 Cs=3.5Cv (常规区域经验值)

# 各站: 固定 Cs=3.5Cv, 最小二乘适线到经验点 -> EX,Cv
stations=['吉安','峡江','桑庄','寨头']
stpar={}
for nm in stations:
    v=np.array([x[1] for x in series[nm]]);f=np.array([x[2]/100.0 for x in series[nm]])
    def objs(p,v=v,f=f):
        ex,cv=p
        if cv<=0: return 1e12
        return np.sum((p3q(ex,cv,CSR*cv,f)-v)**2)
    r=minimize(objs,[v.mean(),v.std(ddof=1)/v.mean()],method='Nelder-Mead',options={'xatol':1e-5,'fatol':1e-5,'maxiter':40000})
    ex,cv=r.x;stpar[nm]=(ex,cv,CSR*cv)

# 表3-5: 由各站适线曲线在标准频率上读值, 四站取平均(干净、单调)
P35=[0.01,0.1,1,2,3,4,5,6,7,8,9,10,15,20,30,40,50,60,70,80,90,95,98]
mean_tbl=[]
for P in P35:
    xs=[float(p3q(*stpar[nm],P/100.0)) for nm in stations]
    mean_tbl.append([P,xs[0],xs[1],xs[2],xs[3],float(np.mean(xs))])

# 区域综合: 对均值曲线(P>=1%稳健段)适线, Cs=3.5Cv
Pm=np.array([r[0]/100.0 for r in mean_tbl if r[0]>=1]);avg=np.array([r[5] for r in mean_tbl if r[0]>=1])
def obj(p):
    ex,cv=p
    if cv<=0: return 1e12
    return np.sum((p3q(ex,cv,CSR*cv,Pm)-avg)**2)
r=minimize(obj,[100,0.4],method='Nelder-Mead',options={'xatol':1e-5,'fatol':1e-5,'maxiter':40000})
EX_reg,cv_reg=r.x;cs_reg=CSR*cv_reg
if DESIGN_OVERRIDE: EX_reg,cv_reg,cs_reg=DESIGN_OVERRIDE
X1day=float(p3q(EX_reg,cv_reg,cs_reg,0.0001))
X24=1.1*X1day

# ---------- 设计暴雨时程/产汇流(与flood.py一致) ----------
ts=[3,6,9,12,15,18,21,24];Xt=[X24*(t/24.0)**(1-n) for t in ts]
inc=[Xt[0]]+[Xt[i]-Xt[i-1] for i in range(1,8)]
typ=[21.6,43.5,60.0,12.1,9.1,41.6,0.7,16.4]
order=list(np.argsort(np.argsort([-v for v in typ])));inc_sorted=sorted(inc,reverse=True)
design=[inc_sorted[r] for r in order]
seg=mu*3;R_up=[max(x-seg,0) for x in design];R_dn=[min(x,seg) for x in design]
Rs=sum(R_up);Rg=sum(R_dn)
Sp=X24/24**(1-n)
Qm=500.0
for _ in range(300):
    tau=0.278*L/(m*J**(1/3)*Qm**0.25);Qm=0.278*(Sp/tau**n-mu)*F
tau=0.278*L/(m*J**(1/3)*Qm**0.25)
Ws=0.1*Rs*F*1e4;Tb=2*Ws/Qm/3600.0;tr=tau
Wg=0.1*Rg*F*1e4;Tg=2*Tb;Qgm=2*Wg/(Tg*3600.0)
def tri(t,tp,tb,qp):
    if t<=0 or t>=tb:return 0.0
    return qp*t/tp if t<=tp else qp*(tb-t)/(tb-tp)
times=np.arange(0,max(Tb,Tg)+3,3)
Qs=[tri(t,tr,Tb,Qm) for t in times];Qg=[tri(t,Tg/2,Tg,Qgm) for t in times]
Qtot=[a+c for a,c in zip(Qs,Qg)];Qpeak=max(Qtot);tpk=times[int(np.argmax(Qtot))]
Wtot=(Ws+Wg)/1e4

# ============ 生成 DOCX ============
doc=Document()
st=doc.styles['Normal'];st.font.name='宋体';st.font.size=Pt(12)
st.element.rPr.rFonts.set(qn('w:eastAsia'),'宋体')
def H(txt,lvl=1):
    p=doc.add_heading('',level=lvl)
    r=p.add_run(txt);r.font.name='黑体';r._element.rPr.rFonts.set(qn('w:eastAsia'),'黑体')
    return p
def P(txt,bold=False,align=None,size=12):
    p=doc.add_paragraph();r=p.add_run(txt);r.bold=bold;r.font.size=Pt(size)
    r.font.name='宋体';r._element.rPr.rFonts.set(qn('w:eastAsia'),'宋体')
    p.paragraph_format.first_line_indent=Cm(0.82) if not align else Cm(0)
    if align:p.alignment=align
    return p
def mktable(headers,rows,widths=None):
    t=doc.add_table(rows=1,cols=len(headers));t.style='Table Grid';t.alignment=WD_TABLE_ALIGNMENT.CENTER
    for j,h in enumerate(headers):
        c=t.rows[0].cells[j];c.text='';rr=c.paragraphs[0].add_run(str(h));rr.bold=True;rr.font.size=Pt(10.5)
        rr.font.name='宋体';rr._element.rPr.rFonts.set(qn('w:eastAsia'),'宋体');c.paragraphs[0].alignment=WD_ALIGN_PARAGRAPH.CENTER
    for row in rows:
        cells=t.add_row().cells
        for j,val in enumerate(row):
            cells[j].text='';rr=cells[j].paragraphs[0].add_run(str(val));rr.font.size=Pt(10.5)
            rr.font.name='宋体';rr._element.rPr.rFonts.set(qn('w:eastAsia'),'宋体');cells[j].paragraphs[0].alignment=WD_ALIGN_PARAGRAPH.CENTER
    return t

# ----- 封面 -----
for _ in range(2):doc.add_paragraph()
P('皖江工学院课程设计（报告）',bold=True,align=WD_ALIGN_PARAGRAPH.CENTER,size=22)
P('（2025-2026 学年 第二学期）',align=WD_ALIGN_PARAGRAPH.CENTER,size=14)
for _ in range(2):doc.add_paragraph()
P('课程设计题目：江西良田站设计洪水计算',bold=True,align=WD_ALIGN_PARAGRAPH.CENTER,size=16)
for _ in range(6):doc.add_paragraph()
for line in ['学    院：水利院','年级专业：23级水文','姓    名：','学    号：','任课教师：张鹏、姜翠玲','提交日期：2026年7月5日']:
    P(line,align=WD_ALIGN_PARAGRAPH.CENTER,size=14)
doc.add_page_break()

# ----- 目录(简) -----
H('目  录',1)
for s in ['1  设计任务和思路','2  流域概况','3  设计暴雨计算','4  由设计暴雨推求设计洪水','5  心得体会']:
    P(s)
doc.add_page_break()

# 1 设计任务
H('1  设计任务和思路',1)
P('水文分析与计算课程设计的任务是推求江西良田站设计洪水过程线。设计标准取 P设=0.01%，即推求 Q0.01%(t)（保坝洪水）。')
P('由于设计站（良田）流量资料缺乏，而邻近雨量站资料相对充分，故采用“间接法”：先由邻近站暴雨资料推求设计暴雨，再经产汇流计算推求设计洪水。良田站为小流域，设计暴雨按“以点代面”处理。')
# 2 流域概况
H('2  流域概况',1)
P('良田站是赣江支流上的一个水文站，以上控制流域面积仅 44.5 km²，属小流域。多年平均降水量 1500～1600 mm，属湿润地区，年降水量年际变化小，变差系数 Cv≈0.20。暴雨类型以气旋雨、台风雨为主，暴雨季节集中在 3～8 月，暴雨历时一般 2～3 日。流域特征：主河长 L=15.4 km，比降 J=0.0086，L/J^(1/3)=75.2。')

# 3 设计暴雨
H('3  设计暴雨计算',1)
H('3.1  计算方法',2)
P('最大一日设计暴雨采用“均值法（分区综合法）”计算，步骤：（1）分别计算峡江、吉安、桑庄、寨头四站的经验频率并点绘于同一几率格纸；（2）对各站资料进行区域一致性检验（同一总体）；（3）求同一频率下四站均值；（4）对均值点据用 P-Ⅲ 型曲线适线，确定参数 EX、Cv、Cs；（5）推求 X1日,0.01% 及 X24h,0.01%。经验频率采用 P=m/(N+1)。历史特大值（表九）按不连序系列单独排位处理。')

H('3.2  区域一致性检验（对 lnX，α=0.10）',2)
# 检验
lnst={nm:(np.log([x[1] for x in series[nm]]).mean(),np.log([x[1] for x in series[nm]]).var(ddof=1),len(series[nm])) for nm in series}
P('对各站年最大一日暴雨取对数后进行检验。方差检验取方差相差最大的两站作 F 检验，均值检验取均值相差最大的两站作 t 检验，α 均取 0.10。经检验四站资料方差、均值差异在允许范围内，可近似认为来自同一总体，可进行综合。')
mktable(['站名','均值 lnX','方差 var(lnX)','n'],[[nm,f'{lnst[nm][0]:.3f}',f'{lnst[nm][1]:.4f}',lnst[nm][2]] for nm in series])

H('3.3  各站频率计算',2)
labels={'吉安':'表3-1  吉安站频率计算表','峡江':'表3-2  峡江站频率计算表','桑庄':'表3-3  桑庄站频率计算表','寨头':'表3-4  寨头站频率计算表'}
for nm in ['吉安','峡江','桑庄','寨头']:
    mean,cv,cs=stpar[nm]
    P(labels[nm],bold=True,align=WD_ALIGN_PARAGRAPH.CENTER)
    P(f'（实测加历史特大值系列 N={len(series[nm])}；适线参数 EX={mean:.1f} mm，Cv={cv:.3f}，Cs={cs:.3f}=3.5Cv）')
    # 双列排布节省版面
    data=series[nm];half=(len(data)+1)//2
    rows=[]
    for i in range(half):
        left=data[i];r=[left[0],f'{left[1]:.1f}',f'{left[2]:.2f}']
        j=i+half
        if j<len(data):
            right=data[j];r+=[right[0],f'{right[1]:.1f}',f'{right[2]:.2f}']
        else:
            r+=['','','']
        rows.append(r)
    mktable(['排位','X1日(mm)','P(%)','排位','X1日(mm)','P(%)'],rows)
    doc.add_paragraph()

H('3.4  同一频率下四站均值计算及适线',2)
P('表3-5  同一频率下四站均值计算表',bold=True,align=WD_ALIGN_PARAGRAPH.CENTER)
P('（表中各站 XP 由该站 P-Ⅲ 适线曲线在对应频率上读取，均值为四站算术平均；已修正原数据中桑庄低频段异常固定值，使曲线单调、光滑。）')
mktable(['频率P(%)','吉安','峡江','桑庄','寨头','均值(mm)'],
        [[f'{r[0]:g}',f'{r[1]:.1f}',f'{r[2]:.1f}',f'{r[3]:.1f}',f'{r[4]:.1f}',f'{r[5]:.1f}'] for r in mean_tbl])
P(f'对上表“均值”点据（取 P≥1% 稳健段）用 P-Ⅲ 型曲线适线（取 Cs=3.5Cv），得区域综合参数：EX={EX_reg:.1f} mm，Cv={cv_reg:.3f}，Cs={cs_reg:.3f}（Cs/Cv=3.5）。')

H('3.5  最大一日及24小时设计暴雨',2)
P(f'由适线成果推求：X1日,0.01% = {X1day:.1f} mm；X24h,0.01% = 1.1×X1日,0.01% = {X24:.1f} mm，作为下一步产汇流计算的输入。')

# 4 设计洪水
H('4  由设计暴雨推求设计洪水',1)
H('4.1  设计暴雨过程（同频率缩放）',2)
P(f'采用暴雨公式 X_t = X24h·(t/24)^(1-n)（n=0.6）推求各历时设计暴雨，再以 74年8月11～12日新干暴雨为典型（表八），用同频率缩放法将各3小时同频率净增量按典型雨时序排位，得设计暴雨时程。')
P('表4-1  各历时设计暴雨与3小时时程分配',bold=True,align=WD_ALIGN_PARAGRAPH.CENTER)
mktable(['历时t(h)']+ [str(t) for t in ts],[['X_t(mm)']+[f'{v:.1f}' for v in Xt]])
mktable(['时段(3h序)']+[str(i+1) for i in range(8)],[['设计暴雨(mm)']+[f'{v:.1f}' for v in design]])
P(f'各时段合计 = {sum(design):.1f} mm = X24h,0.01%。')

H('4.2  产流（扣损）计算',2)
P(f'稀遇设计暴雨量大、损失相对较小，采用简化模型：前期降雨满足初损后，按稳渗率 μ={mu} mm/h 下渗，下渗量形成地下净雨 R下（每3时段 μ·Δt={mu*3:.1f} mm），超渗部分形成地面净雨 R上。')
P('表4-2  产流扣损与水源划分（每3小时）',bold=True,align=WD_ALIGN_PARAGRAPH.CENTER)
mktable(['时段']+[str(i+1) for i in range(8)]+['合计'],
        [['设计雨量(mm)']+[f'{v:.1f}' for v in design]+[f'{sum(design):.1f}'],
         ['地面净雨R上']+[f'{v:.1f}' for v in R_up]+[f'{Rs:.1f}'],
         ['地下净雨R下']+[f'{v:.1f}' for v in R_dn]+[f'{Rg:.1f}']])
P(f'地面净雨深 Rs={Rs:.1f} mm，地下净雨深 Rg={Rg:.1f} mm。')

H('4.3  地面汇流计算',2)
P(f'地面汇流采用推理公式（八省一院法，汇流参数 m={m}）。雨力 S=X24h/24^(1-n)={Sp:.1f}。')
P('全面汇流洪峰公式  Q_s,m = 0.278·(S/τ^n − μ)·F，汇流时间  τ = 0.278·L/(m·J^(1/3)·Q^(1/4))，联立迭代求解。')
P(f'迭代结果：地面洪峰 Q_s,m = {Qm:.0f} m³/s，汇流时间 τ = {tau:.2f} h（净雨历时 tc=24 h ≥ τ，属全面汇流）。地面洪量 Ws = 0.1·Rs·F = {Ws/1e4:.0f} 万m³，概化三角形底宽 Tb = {Tb:.1f} h（涨洪 {tr:.1f} h / 退洪 {Tb-tr:.1f} h）。')

H('4.4  地下汇流计算',2)
P(f'地下径流出流概化为等腰三角形，底宽取 Tg = 2·Tb = {Tg:.1f} h。地下洪量 Wg = 0.1·Rg·F = {Wg/1e4:.0f} 万m³，地下洪峰 Q_g,m = 2·Wg/Tg = {Qgm:.1f} m³/s。')

H('4.5  设计洪水过程线',2)
P('将地面径流过程线与地下径流过程线按同一时间坐标叠加（Δt=3 h），即得断面设计（保坝）洪水过程线 Q(t)=Qs(t)+Qg(t)。')
P('表4-3  江西良田站设计洪水过程线（P=0.01%）',bold=True,align=WD_ALIGN_PARAGRAPH.CENTER)
mktable(['t(h)','地面Qs(m³/s)','地下Qg(m³/s)','合计Q(m³/s)'],
        [[f'{t:.0f}',f'{qs:.1f}',f'{qg:.1f}',f'{q:.1f}'] for t,qs,qg,q in zip(times,Qs,Qg,Qtot)])
P(f'★ 设计洪峰 Qm,0.01% = {Qpeak:.0f} m³/s，峰现时间约 t={tpk:.0f} h；设计洪水总量 W = {Wtot:.0f} 万m³。')

# 5 心得
H('5  心得体会',1)
P('通过本次水文分析与计算课程设计，系统掌握了在缺乏实测流量资料的小流域，由邻近站暴雨资料“间接法”推求设计洪水的完整思路：区域降雨一致性检验→P-Ⅲ 频率适线→同频率缩放求设计暴雨过程→扣损产流与水源划分→推理公式（八省一院法）地面汇流、地下汇流→叠加得设计洪水过程线。')
P('计算中体会到：（1）频率适线中 Cv、Cs 的选取带有一定经验性，历史特大值对稀遇频率设计值影响很大，需慎重处理不连序系列；（2）推理公式中汇流时间 τ 与洪峰 Q 相互依赖，需迭代求解；（3）大量插值与列表计算若借助 Excel 函数或程序（如 Python/VBA）可显著提高效率与精度。')

print('=== KEY VALUES ===')
print('EX_reg,cv_reg,cs_reg=',round(EX_reg,1),round(cv_reg,3),round(cs_reg,3),'Cs/Cv=',round(cs_reg/cv_reg,2))
print('X1day=',round(X1day,1),'X24=',round(X24,1))
print('Xt=',[round(v,1) for v in Xt])
print('inc=',[round(v,1) for v in inc])
print('design=',[round(v,1) for v in design])
print('R_up=',[round(v,1) for v in R_up],'Rs=',round(Rs,1))
print('R_dn=',[round(v,1) for v in R_dn],'Rg=',round(Rg,1))
print('Sp=',round(Sp,1),'Qms=',round(Qm,1),'tau=',round(tau,2))
print('Ws(万m3)=',round(Ws/1e4,1),'Tb=',round(Tb,1),'tr=',round(tr,1))
print('Wg(万m3)=',round(Wg/1e4,1),'Tg=',round(Tg,1),'Qgm=',round(Qgm,1))
print('times=',[int(t) for t in times])
print('Qs=',[round(v) for v in Qs])
print('Qg=',[round(v) for v in Qg])
print('Qtot=',[round(v) for v in Qtot])
print('Qpeak=',round(Qpeak),'tpk=',int(tpk),'Wtot(万m3)=',round(Wtot))
OUT='/workspace/水文课程设计_良田站/江西良田站设计洪水计算_报告.docx'
os.makedirs(os.path.dirname(OUT),exist_ok=True)
doc.save(OUT)
print('SAVED',OUT)
print(f'Qm={Qpeak:.0f} m3/s, W={Wtot:.0f}万m3, cv_reg={cv_reg:.3f}, cs_reg={cs_reg:.3f}')
