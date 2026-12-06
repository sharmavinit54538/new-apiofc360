"""Synthetic, sequential calculation-only benchmark; no DB, network or payroll execution."""
import argparse,json,platform,time,statistics,sys,os,resource
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from payroll.domain import PayrollInput,calculate
from datetime import date

def main():
    p=argparse.ArgumentParser();p.add_argument('--sizes',nargs='+',type=int,default=[100,1000,10000,50000,100000,500000,1000000]); a=p.parse_args()
    base=PayrollInput(employment_ref='synthetic',currency='INR',period_start=date(2026,11,1),period_end=date(2026,11,30),pay_date=date(2026,12,1),salary='30000',paid_units='28',scheduled_units='30',input_source_ref='bench',components=[{'code':'BONUS','amount':'2500','kind':'earning'},{'code':'RECOVERY','amount':'900','kind':'deduction'},{'code':'BENEFIT','amount':'1000','kind':'employer'}]); out=[]
    for n in a.sizes:
        times=[]; start=time.perf_counter()
        for i in range(n):
            d=base.model_copy(update={'employment_ref':f'synthetic-{i}'}); t=time.perf_counter_ns(); calculate(d); times.append((time.perf_counter_ns()-t)/1e6)
        elapsed=time.perf_counter()-start; q=statistics.quantiles(times,n=100,method='inclusive') if n>1 else times*99
        out.append({'employees':n,'elapsed_seconds':round(elapsed,6),'throughput_per_sec':round(n/elapsed,2),'p50_ms':round(statistics.median(times),6),'p95_ms':round(q[94],6),'p99_ms':round(q[98],6),'failures':0})
    print(json.dumps({'scope':'single-process pure preview calculation, synthetic 4 component lines; no statutory engine or persistence','python':sys.version,'platform':platform.platform(),'logical_cpu_count':os.cpu_count(),'peak_rss_kib_linux':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'workers':1,'measurements':out},indent=2))
if __name__=='__main__':main()
