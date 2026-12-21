# Python 3.12 | pip install geopandas pyarrow folium
from pathlib import Path
from urllib.request import urlretrieve
import geopandas as g, folium
base='https://opendata.geoportal.gov.pl/bdot10k/schemat2021/GeoParquet/'
def load(code):
 f=Path('OT_'+code+'.parquet')
 if not f.exists(): urlretrieve(base+f.name,f)
 a=g.read_parquet(f,filters=[('TERYT','=','1261')]).rename_geometry('geometry')
 assert a.crs.to_epsg()==2180
 a['WERSJA']=a.WERSJA.astype(str)
 return a[['LOKALNYID','TERYT','RODZAJ','WERSJA','KATEGORIAISTNIENIA','geometry']].copy()
t=load('BUIT_P').query("RODZAJ=='transformator'")
z=load('BUIT_A').query("RODZAJ=='zespół transformatorów'")
l=load('SULN_L')
l['klasa']=l.RODZAJ.str.split().str[2].map({'średniego':'SN','wysokiego':'WN','najwyższego':'NN'})
assert l.klasa.notna().all()
l['dl_m']=l.length.round(1)
p=load('KUKO_A').query("RODZAJ in ['parking','stacja paliw']").copy().reset_index(drop=True)
p['pow_m2']=p.area.round()
c=p.copy()
c.geometry=p.representative_point()
assert c.within(p).all()
def coords(a):
 w=a.to_crs(4326)
 a['lat']=w.geometry.y.round(7)
 a['lon']=w.geometry.x.round(7)
coords(t);coords(c)
for name,a in [('trafo',t),('zespol',z),('SN',l[l.klasa=='SN'])]:
 idx,dist=a.sindex.nearest(c.geometry,return_all=False,return_distance=True)
 assert list(idx[0])==list(range(len(c)))
 c['d_'+name+'_m']=dist.round(1)
 c['id_'+name]=a.iloc[idx[1]].LOKALNYID.values
print(c.groupby('RODZAJ')[['d_trafo_m','d_SN_m']].median(),l.groupby('klasa').dl_m.sum())
out=Path('wynik');out.mkdir(exist_ok=True)
gp=out/'Krakow_EV.gpkg'
for name,a in [('transformatory',t),('zespoly',z),('linie',l),('tereny',p),('kandydaci',c)]:
 assert a.is_valid.all() and a.LOKALNYID.is_unique
 a.to_file(gp,layer=name,driver='GPKG',index=False)
 assert len(g.read_file(gp,layer=name))==len(a)
 if name in ['transformatory','kandydaci']:a.drop(columns='geometry').to_csv(out/(name+'.csv'),index=False,encoding='utf-8-sig')
m=folium.Map([50.06,19.94],zoom_start=11,tiles='OpenStreetMap',control_scale=True,prefer_canvas=True)
for a,title,color in [(l[l.klasa=='WN'],'WN','#a855f7'),(l[l.klasa=='NN'],'NN','#d13460'),(l[l.klasa=='SN'],'SN','#087ea4'),(z,'Zespoły transformatorów','#b54b00'),(t,'Transformatory','#e98600'),(c[c.RODZAJ=='parking'],'Parkingi','#00835e'),(c[c.RODZAJ=='stacja paliw'],'Stacje paliw','#203354')]:
 fields=['RODZAJ']
 if 'd_SN_m' in a:fields+=['d_trafo_m','d_zespol_m','d_SN_m']
 folium.GeoJson(a[fields+['geometry']].to_crs(4326),name=f'<b style="color:{color}">● {title} ({len(a)})</b>',marker=folium.CircleMarker(radius=5 if len(fields)>1 else 3,fill=True),style_function=lambda f,col=color:dict(color=col,weight=2,fillOpacity=.8),tooltip=folium.GeoJsonTooltip(fields=fields,aliases=['Obiekt']+(['Transformator (m)','Zespół (m)','Linia SN (m)'] if len(fields)>1 else []))).add_to(m)
folium.LayerControl(collapsed=False).add_to(m)
m.get_root().html.add_child(folium.Element('<div style="position:fixed;bottom:32px;left:12px;z-index:999;background:white;padding:10px;font:14px Arial"><b>Kraków • Lokalizacje EV</b><br>GUGiK / BDOT10k · odległości w linii prostej<br>Możliwość przyłączenia wymaga weryfikacji.</div>'))
m.save(str(out/'Mapa_EV.html'))
