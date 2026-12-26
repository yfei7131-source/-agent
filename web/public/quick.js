const $=id=>document.getElementById(id),names={mask:'阻焊桥',spacing:'走线间距',bridge:'钢网桥宽',copper:'铜层',maskExpose:'阻焊露铜',edge:'板边间距',fid:'基准点',bom:'物料清单',pos:'贴片坐标',pasteMissing:'锡膏层缺失',extra:'多余开口',missing:'缺失开口',shift:'开口偏移',areaRatio:'面积比',aspect:'宽厚比',volume:'开口体积',coverage:'覆盖率',part:'物料',package:'封装',dnp:'不贴装',side:'面别',angle:'角度',position:'位置',assembly:'装配间距',qty:'数量',holeMatch:'孔位匹配',width:'线宽',drill:'钻孔',ring:'孔环'};
let all=[],shown=[],demoBoard='',sample=false,points=[],term='',serial=0;
function parse(raw){
 let data=[],row=[],s='',q=false;
 for(let i=0;i<=raw.length;i++){let c=raw[i]??'\n';if(c==='"'){if(q&&raw[i+1]==='"'){s+='"';i++}else q=!q}
 else if(!q&&(c===','||c==='\n')){row.push(s.trim());s='';if(row.length>150)throw Error();if(c==='\n'){if(row.some(Boolean))data.push(row);row=[];if(data.length>20001)throw Error()}}else s+=c}
 let h=data.shift();if(q||!data.length||!['rule','object','value','status'].every(k=>h.includes(k)))throw Error();
 return data.map(a=>{let r=Object.fromEntries(h.map((k,i)=>[k,a[i]||'']));try{let xy=JSON.parse(r.xy);if(Array.isArray(xy)&&xy.length===2&&xy.every(Number.isFinite))r.pt=xy}catch{}return r})
}
function render(){
 const filter=$('status').value;
 shown=all.filter(r=>(!filter||r.status===filter)&&(!term||(term==='钢网'?['bridge','areaRatio','aspect','shift','coverage','volume','extra','missing','pasteMissing'].includes(r.rule):[names[r.rule],r.rule,r.object,r.id].join(' ').toLowerCase().includes(term))));
 $('answer').textContent='共 '+all.length+' 项检查，'+all.filter(x=>x.status==='FAIL').length+' 项异常。当前匹配 '+shown.length+' 项。'+(!shown.length?'请调整关键词或状态。':'');
 $('rows').replaceChildren();shown.forEach((r,i)=>{let tr=$('rows').insertRow();for(let v of [names[r.rule]||r.rule,r.object,r.value+' '+(r.unit||''),r.status])tr.insertCell().textContent=v;tr.lastChild.className=r.status==='FAIL'?'bad':r.status==='PASS'?'ok':'';tr.onclick=()=>select(i);tr.tabIndex=0;tr.onkeydown=e=>{if(e.key==='Enter')select(i)}});select(0);$('save').disabled=!shown.length
}
function select(i){
 const r=shown[i],table=$('rows');table.querySelector('.active')?.classList.remove('active');table.rows[i]?.classList.add('active');
 $('info').textContent=r?[(names[r.rule]||r.rule)+'   /   '+r.object,'报告值  '+r.value+' '+(r.unit||'')+'     判据  '+(r.op||'').replace(/^'/,'')+' '+(r.limit||'—'),'坐标  '+(r.pt?r.pt.join(', ')+' mm':'未提供'),'来源  '+(r.source||r.id||'—'),r.note].filter(Boolean).join('\n'):'无匹配项';
 const c=$('map').getContext('2d');c.clearRect(0,0,800,540);c.strokeStyle='#20474b';for(let a=0;a<800;a+=30){c.strokeRect(a,0,0,540);c.strokeRect(0,a,800,0)}
 let pts=all.map(x=>x.pt).filter(Boolean),xs=pts.map(p=>p[0]),ys=pts.map(p=>p[1]),x0=sample?0:Math.min(0,...xs),y0=sample?0:Math.min(0,...ys),w=sample?40:Math.max(1,...xs)-x0,h=sample?30:Math.max(1,...ys)-y0,k=Math.min(710/w,460/h),X=x=>400+(x-x0-w/2)*k,Y=y=>270+(y-y0-h/2)*k;
 $('maplabel').textContent=sample?'P40 · 双面投影 / mm':'报告坐标分布 / mm';
 if(sample){c.fillStyle='#14594f';c.fillRect(X(0),Y(0),40*k,30*k);c.strokeStyle='#6cad92';c.lineWidth=2;c.strokeRect(X(0),Y(0),40*k,30*k);
 for(let m of demoBoard.matchAll(/\(segment \(start ([\d.]+) ([\d.]+)\) \(end ([\d.]+) ([\d.]+)\) \(width ([\d.]+)/g)){c.strokeStyle='#ccb673';c.lineWidth=+m[5]*k;c.beginPath();c.moveTo(X(+m[1]),Y(+m[2]));c.lineTo(X(+m[3]),Y(+m[4]));c.stroke()}
 for(let m of demoBoard.matchAll(/\(footprint [^\n]*?\(at ([\d.]+) ([\d.]+).*?Reference" "([^"]+)"/gs)){let x=X(+m[1]),y=Y(+m[2]);c.fillStyle='#acc9b8';c.font='15px monospace';c.fillText(m[3],x-9,y-14);c.fillStyle='#b3a674';c.fillRect(x-9,y-5,18,10)}
 }
 points=[];shown.forEach((a,j)=>{if(!a.pt)return;let x=X(a.pt[0]),y=Y(a.pt[1]);points.push({x,y,j});c.fillStyle=a.status==='FAIL'?'#ff9b60':'#74dbc4';c.beginPath();c.arc(x,y,7,0,7);c.fill()});
 if(r?.pt){let x=X(r.pt[0]),y=Y(r.pt[1]);c.strokeStyle='white';c.lineWidth=3;c.beginPath();c.arc(x,y,15,0,7);c.stroke()}
}
$('map').onclick=e=>{let a=points.find(p=>Math.hypot(p.x-e.offsetX*800/e.target.clientWidth,p.y-e.offsetY*540/e.target.clientHeight)<16);if(a){select(a.j);$('rows').rows[a.j].scrollIntoView({block:'nearest'})}};
function ask(t){$('query').value=t;$('status').value=/异常|风险|问题/.test(t)?'FAIL':'';term=t.toLowerCase().replace(/有哪些|查看|所有|全部|异常|问题|风险|[？?\s]/g,'');render()}
$('ask').onsubmit=e=>{e.preventDefault();ask($('query').value)};document.querySelectorAll('nav button:not(#calc)').forEach(b=>b.onclick=()=>ask(b.textContent));$('status').onchange=render;
async function openReport(f){let n=++serial;try{if(f?.size>8000000)throw Error();let list=parse(f?await f.text():await (await fetch('sample.csv')).text());if(!f)demoBoard=await(await fetch('demo.txt')).text();if(n!==serial)return;all=list;sample=!f;window.reportChanged?.();$('fileName').textContent=f?f.name:'P40 · B 版 / 合成评审样板';ask('全部异常');$('query').value=''}catch{$('answer').textContent='导入失败，保留原报告。请选择含 rule、object、value、status 列的 UTF-8 CSV，限 8 MB、2 万行。'}}
$('file').onchange=e=>{if(e.target.files.length)openReport(e.target.files[0]);e.target.value=''};$('demo').onclick=()=>openReport();openReport();
$('save').onclick=()=>{let keys=['id','rule','object','value','op','limit','unit','status','xy','source','note'];let csv=[keys,...shown.map(r=>keys.map(k=>r[k]||''))].map(a=>a.map(v=>'"'+v.replace(/^[=+@-]/,"'$&").replaceAll('"','""')+'"').join(',')).join('\r\n');let a=document.createElement('a');a.href=URL.createObjectURL(new Blob(['\ufeff',csv],{type:'text/csv'}));a.download='review.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)};
function calc(){let [a,b,t]=Array.from(document.querySelectorAll('#box input'),v=>Number(v.value));$('result').textContent=[a,b,t].every(v=>v>0&&Number.isFinite(v))?'面积比 '+(a*b/(2*t*(a+b))).toFixed(3)+' · 理论体积 '+(a*b*t).toFixed(5)+' mm³':'请填写正数'}
$('box').oninput=calc;$('calc').onclick=()=>{calc();$('box').showModal()};
;
(()=>{
const picker=document.createElement('input');picker.type='file';picker.accept='.kicad_pcb';picker.hidden=true;
const label=document.createElement('label');label.className='pick';label.textContent='导入 KiCad 原板';label.append(picker);$('demo').after(label);
picker.onchange=async()=>{
 const f=picker.files[0];picker.value='';if(!f)return;
 const n=++serial;
 try{
 if(f.size>8000000)throw Error();
 const raw=await f.text();if(!/^\s*\(kicad_pcb\b/.test(raw))throw Error();
 const input=prompt('输入最小允许线宽（mm），仅检查直线铜段。留空取消。');
 if(!input?.trim()||n!==serial)return;
 const min=Number(input);if(!Number.isFinite(min)||min<=0||min>100)throw Error();
 const list=[];let depth=0,start=-1;
 for(const m of raw.matchAll(/"(?:[^"\\]|\\.)*"|;[^\n]*|[()]/g)){
 if(m[0]==='('){if(depth===1&&/^\(segment\s/.test(raw.slice(m.index,m.index+12)))start=m.index;depth++}
 if(m[0]===')'){
 depth--;if(depth<0)throw Error();
 if(depth===1&&start>=0){
 const block=raw.slice(start,m.index+1);start=-1;
 const read=name=>block.split('('+name+' ')[1]?.split(')')[0].trim().split(/\s+/).map(Number);
 const a=read('start'),b=read('end'),w=read('width')?.[0];
 if(a?.length!==2||b?.length!==2||![...a,...b,w].every(Number.isFinite)||w<=0||list.length>=20000)throw Error();
 const id='T'+(list.length+1);
 list.push({id:'width/'+id,rule:'width',object:id,value:String(w),op:'>=',limit:String(min),unit:'mm',status:w>=min?'PASS':'FAIL',pt:a,xy:JSON.stringify(a),source:'KiCad segment '+id,note:'终点 '+b.join(', ')+' mm，仅按输入阈值检查直线段宽度'})
 }
 }
 }
 if(depth!==0||!list.length)throw Error();
 sample=false;all=list;window.reportChanged?.();$('fileName').textContent=f.name+' · 仅直线段线宽 / 用户限值 '+min+' mm';ask('全部异常')
 }catch{$('answer').textContent='无法解析或限值无效。仅支持标准 KiCad 直线段，8 MB、2 万段以内。'}
};
})();
