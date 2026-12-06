const fs=require('fs');const src=fs.readFileSync(require('path').join(__dirname,'..','ezcad','index.html'),'utf8');
const grab=n=>{const i=src.indexOf('function '+n+'(');let d=0,j=src.indexOf('{',i);for(let k=j;k<src.length;k++){if(src[k]==='{')d++;if(src[k]==='}'){d--;if(!d)return src.slice(i,k+1)}}};
let unit='in';eval(grab('parseLength')+grab('lengthExpression')+grab('parseLengthLegacy')+';globalThis.P=parseLength');
global.lengthUnit=()=>unit;
const cases=[['1.5',38.1],['1/4',6.35],['1 1/4',31.75],['1 1/4 in',31.75],['2 in + 3 mm',53.8],['(1.5 + 1/4)*2',88.9],['3mm',3],['25 mm + 1',50.4],['1ft - 2in',254],['10 / 4',63.5],['-1/2',-12.7],['2in*3in',NaN],['1/0',NaN],['abc',NaN],['2 +',NaN],['= d1',NaN],['1"+1"',50.8],['1/2 in',12.7],['3/4mm',.75],['2 * 1/2 in',25.4]];
let bad=0;for(const [s,e] of cases){const v=P(s);const ok=Number.isNaN(e)?Number.isNaN(v):Math.abs(v-e)<1e-9;if(!ok){bad++;}console.log(ok?'ok ':'BAD',JSON.stringify(s),v)}
unit='mm';for(const [s,e] of [['10+5',15],['1 in + 5',30.4]]){const v=P(s);console.log(Math.abs(v-e)<1e-9?'ok ':'BAD',s,v);if(Math.abs(v-e)>=1e-9)bad++}
process.exit(bad)
