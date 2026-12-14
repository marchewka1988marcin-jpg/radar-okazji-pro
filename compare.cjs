const fs=require('fs'), assert=require('assert/strict')
const html=fs.readFileSync('static/index.html','utf8')
const lines=html.split('\n')
const names='price positiveArea titleArea area unit comparePricePriority rankEligible date geo distance withinRadius normalizeSearch propertyType special uniqueProperties compareLocal'.split(' ')
const code=lines.filter(l=>names.some(n=>l.startsWith('function '+n+'('))||/^(var matches=Array.from\(t.matchAll|var radiusCenters=| const x=a.local_rank| if\(!x\|\|!y\)return Number| return y.discount)/.test(l)).map(l=>l.startsWith(' return y.discount')?l+'}':l).join('\n')
const {withinRadius,uniqueProperties,unit,price,special,compareLocal,comparePricePriority}=new Function("var selectedCenter='blachownia',radiusChoices=[0,5,10,25,50];\n"+code+'\nreturn {'+names+'}')()
const fake=(location,lat)=>({location,geo:{lat,lon:18.96389,radius_checked:true}})
assert(withinRadius(fake('Blachownia',50.79),0))
assert(!withinRadius(fake('Łojki',50.79),0))
assert(withinRadius(fake('Łojki',50.82),5))
assert(!withinRadius(fake('Łojki',50.83),5))
assert(!withinRadius(fake('Blachownia',51.3),50))
assert(!withinRadius({},50))
const rows=JSON.parse(fs.readFileSync('rows.json'))
let csv=['km;przed;po;status;lokalizacja;tytuł;PLN;PLN/m²;mediana;próba;poniżej mediany (%);URL']
for(const r of [0,5,50]){
 const pool=rows.filter(o=>withinRadius(o,r)&&!o.archived&&o.title&&/^https:\/\//.test(o.url)&&((price(o)&&unit(o))||special(o)))
 const old=uniqueProperties(pool.slice().sort((a,b)=>comparePricePriority(a,b)))
 const now=uniqueProperties(pool.slice().sort(compareLocal))
 const key=o=>o.duplicate_group||o.url
 const positions=new Map(old.map((o,i)=>[key(o),i+1]))
 const ranked=now.filter(o=>o.local_rank)
 assert.equal(old.length,now.length)
 assert.deepEqual(now.slice(0,ranked.length),ranked)
 console.log(r,now.length,ranked.length,old.slice(0,3).map(o=>[o.location,unit(o),o.title.slice(0,34)]))
 for(const [i,o] of now.entries()){
  let x=o.local_rank
  if(x){assert.equal(o.price_kind,'asking');assert(x.sample>=5);assert(Math.abs(unit(o)/x.unit-1)<.001,o.title)}
  let row=[r,positions.get(key(o)),i+1,x?'ranking':o.price_kind==='starting'?'wywoławcza poza rankingiem':'poza rankingiem',o.location,o.title,price(o),unit(o)?.toFixed(2),x?.median,x?.sample,x?.discount,o.url]
  if(i<3)console.log(row.slice(1,-1).join('|'))
  csv.push(row.map(v=>'"'+String(v??'').replace(/^[=+@-]/,"'$&").replaceAll('"','""')+'"').join(';'))
 }
}
fs.writeFileSync('kolejnosc.csv','\ufeff'+csv.join('\r\n'))
