# Prototype only: interest tiers from fields that exist today. Not part of the pipeline.
import duckdb
con = duckdb.connect()
B = lambda s: f"read_parquet('data/bronze/{s}/*.parquet')"
con.execute(f"""
create table size as
select 'au_sa_mindep:'||_native_id uid, max(case size_type_value when 'World-wide Significance' then 5 when 'Significant to Australia' then 4 when 'Significant to SA' then 3 when 'Locally Significant' then 2 when 'Low Significance' then 1 end) lvl, false as not_site from {B('au_sa_mindep')} group by 1
union all select 'au_qld_minocc:'||_native_id, max(case deposit_size when 'GIANT' then 5 when 'LARGE' then 4 when 'MEDIUM' then 3 when 'SMALL' then 2 when 'VERY SMALL' then 1 end), false from {B('au_qld_minocc')} group by 1
union all select 'au_nt_modat:'||_native_id, max(case when OCCUR_SIZE='Large' then 4 when OCCUR_SIZE='Medium' then 3 when OCCUR_SIZE='Small' then 2 when lower(OCCUR_SIZE)='occurrence only' then 1 end), false from {B('au_nt_modat')} group by 1
union all select 'au_vic_minsite:'||_native_id, max(case size_cat when 'MAJOR' then 4 when 'INTERMEDIATE' then 3 when 'MINOR' then 2 end), false from {B('au_vic_minsite')} group by 1
union all select 'au_wa_minedex:'||_native_id, null, bool_or(site_type_ in ('Infrastructure','Other','Target','Geological Observation') or site_sub_t in ('Drillhole','Environment','Processing Plant','Tailings storage facility','Dump (waste)')) from {B('au_wa_minedex')} group by 1
""")
con.execute("""
create table g as select * from read_parquet('data/gold/sites/*/*.parquet');
create table m as select * from read_parquet('data/gold/site_members.parquet');
create table s as select * from read_parquet('data/silver/*/*.parquet');
create table f as
select g.ama_id, coalesce(g.admin1, g.country, 'outside') region, g.is_legacy,
  max(size.lvl) lvl, bool_or(coalesce(size.not_site,false)) not_site,
  bool_or(m.source_id='au_nat_mineview') national,
  bool_or(s.has_production) prod, max(s.working_type) wt, bool_or(s.description is not null or len(s.alt_names)>0) doc,
  bool_or(s.site_class_raw in ('OCCURRENCE','Occurrence','Prospect','PROSPECT') or s.status='UNDEVELOPED') minor
from g join m using(ama_id) join s using(site_uid) left join size on size.uid=m.site_uid group by all;
create table sc as select *,
  (coalesce(0.45*(lvl-1)/4.0,0) + 0.20*national::int + coalesce(0.15*prod::int,0) + coalesce(0.10*(wt='UNDERGROUND')::int,0) + 0.10*doc::int)
   / (0.20 + 0.10 + case when lvl is not null then 0.45 else 0 end + case when prod is not null then 0.15 else 0 end + case when wt is not null then 0.10 else 0 end) score,
  (0.20 + 0.10 + case when lvl is not null then 0.45 else 0 end + case when prod is not null then 0.15 else 0 end + case when wt is not null then 0.10 else 0 end) known
from f;
create table t as select *, case when not_site then 5 when score>=0.6 then 1 when score>=0.4 then 2 when score>=0.25 then 3 when score>=0.1 and not minor then 4 else 5 end tier from sc;
""")
print(con.sql("select region, count(*) n, sum((tier=1)::int) t1, sum((tier=2)::int) t2, sum((tier=3)::int) t3, sum((tier=4)::int) t4, sum((tier=5)::int) t5, round(avg(known),2) known from t group by 1 order by 1"))
print(con.sql("select count(*) n, sum((tier=1)::int) t1, sum((tier=2)::int) t2, sum((tier=3)::int) t3, sum((tier=4)::int) t4, sum((tier=5)::int) t5, sum(not_site::int) not_site, sum((lvl is null)::int) no_size from t"))
print(con.sql("select g.name, t.region, round(score,2) sc, lvl, national from t join g using(ama_id) where tier=1 order by score desc, lvl desc nulls last, g.name limit 25"))
