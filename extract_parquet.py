import pandas as pd
import psycopg2
from sqlalchemy import create_engine

# PostgreSQL connection parameters
db_config = {
    'host': '162.214.101.42',
    'port': '5432',
    'database': 'fmoh_prod',
    'user': 'fmoh_prod_usr',
    'password': 'FL98GFARYBE'
}

# SQL query
query = """
select b.admin_level,c.indicator_key,indicator_txn_date, periodtype,indicator_value, b.geo_admin_level1_name  as country, b.geo_admin_level2_name  as province, b.geo_admin_level3_name  as lga,
b.geo_admin_level4_name as wards,b.geo_admin_level7_name  as facility_name, 'malaria' as disease,agg_indicator_name  as indicator_name
,c.aggregationtype , null as data_element
from
malaria.fact_indicator_data a
join public.dim_geo_location_master b on a.geo_admin_location_key  = b.geo_admin_location_key
join public.dim_indicator_master  c on a.indicator_key  = c.indicator_key
where b.admin_level = 7 and a.periodtype  = 'Monthly'
="""

# Create a connection
conn_str = f"postgresql+psycopg2://{db_config['user']}:{db_config['password']}@{db_config['host']}:{db_config['port']}/{db_config['database']}"
engine = create_engine(conn_str)

# Execute query and load into DataFrame
df = pd.read_sql(query, engine)

# Save as Parquet
df.to_parquet("malaria_data.parquet", engine='pyarrow', index=False)

print("Data extraction completed and saved as 'ncd_data.parquet'")
