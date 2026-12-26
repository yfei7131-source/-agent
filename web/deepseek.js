const $=id=>document.getElementById(id),url='/api/r9/user';
let turns=[],busy=false;
async function req(data,path=url){
 const r=await fetch(path,{method:data?'POST':'GET',headers:{'Content-Type':'application/json','X-MFG':'local'},body:data?JSON.stringify(data):undefined});
 const v=await r.json();if(!r.ok)throw Error(v.reason||'操作被拦截，请检查模式和额度');return v
}
async function state(){
 const v=await req();$('key').placeholder=v.key.configured?'已保存 '+v.key.tail+' · 留空沿用':'请输入新 Key';$('cap').value=v.caps.deepseek/1e6;$('state').textContent=v.state+' · '+v.selected.model+' · 已估算 ¥'+(v.cost.settled/1e6).toFixed(6)+' · 预留 ¥'+v.cost.reserved/1e6+' · 余额度 ¥'+v.cost.available/1e6
}
function line(s,c=''){const el=document.createElement('p');el.textContent=s;el.className=c;$('log').append(el);$('log').scrollTop=$('log').scrollHeight}
function reset(){turns=[];$('log').replaceChildren();$('q').value=''}
function demo(){reset();$('tool').checked=true;$('dims').style.display='flex';$('l').value='.5';$('w').value='.3';$('t').value='.1';$('q').value='钢网厚度0.1mm，开口长度0.5mm，宽度0.3mm。请调用工具计算面积比、宽厚比和理论锡膏体积，并分析脱模风险。'}
function err(e){$('info').textContent=e.message}
$('tool').onchange=()=>{$('dims').style.display=$('tool').checked?'flex':'none'};
$('demo').onclick=demo;$('new').onclick=()=>{reset();$('tool').checked=false;$('tool').onchange()};
$('apply').onclick=async()=>{try{
 const micro=Math.round(Number($('cap').value)*1e6),credential=$('key').value.trim();
 if(credential&&!/^sk-[A-Za-z0-9_-]{12,180}$/.test(credential)||!(micro>0&&micro<=1e6))throw Error('请检查 Key 并设置大于 0、至多 1 元的个人上限');
 $('key').value='';turns=[];$('log').replaceChildren();
 for(const d of [{op:'select',model:'deepseek-flash'},{op:'limit',provider:'deepseek',micro},{op:'mode',mode:'hybrid'},...(credential?[{op:'key',credential}]:[])])await req(d);
 await state();$('info').textContent='已配置。READY 仅表示本机就绪，发送后才确认接通。'
}catch(e){err(e)}};
$('off').onclick=async()=>{try{await req({op:'cancel'});await req({op:'key',credential:''});reset();$('key').value='';await state()}catch(e){err(e)}};
$('stop').onclick=()=>req({op:'cancel'}).then(()=>{$('info').textContent='停止后续调用，已发请求可能计费'}).catch(err);
async function run(offline){
 if(busy)return;
 const question=$('q').value.trim(),dimensions=offline||$('tool').checked?{length_mm:+$('l').value,width_mm:+$('w').value,thickness_mm:+$('t').value}:null;
 if(!offline&&(!question||/sk-[a-z0-9_-]{8,}/i.test(question)))return err(Error('请检查问题，不要输入 Key'));
 if(!offline&&!confirm('将向 DeepSeek 发送本条问题、最近四轮公开对话'+(dimensions?'、尺寸和计算结果，最多两次计费请求':'，一次计费请求')+'。确认不含私密资料并继续？'))return;
 busy=true;for(const id of ['demo','apply','local','send','new','tool'])$(id).disabled=true;
 try{
 $('info').textContent='处理中…';if(!offline)line(question,'me');
 const d=await req(offline?{offline,dimensions}:{question,dimensions,history:turns,confirm:true},'/api/r14/question');
 for(const x of d.steps||[]){
 const a=x.output;line((offline?'离线复算':'DeepSeek → Python')+' · '+x.name+'\n长 × 宽 × 厚  '+Object.values(x.input).join(' × ')+' mm\n面积比 '+a.area_ratio+'　宽厚比 '+a.aspect_ratio+'\n理论体积 '+a.volume_mm3+' mm³ = '+a.volume_um3+' μm³ = '+a.volume_nL+' nL','tool')}
 if(d.state==='SUCCESS'){line('DeepSeek · '+d.rounds+' 次请求\n'+d.content);
 turns=[...turns,{role:'user',content:question+(dimensions?JSON.stringify(dimensions):'')},{role:'assistant',content:d.content.slice(0,3000)}].slice(-8);$('q').value=''}
 $('info').textContent=d.reason|| (offline?'离线完成，没有调用模型':'已收到模型回复 · 本问估算 ¥'+d.cost/1e6);
 await state()
 }catch(e){err(e)}finally{busy=false;for(const id of ['demo','apply','local','send','new','tool'])$(id).disabled=false}
}
$('send').onclick=()=>run(false);$('local').onclick=()=>run(true);$('tool').onchange();state().catch(err);

$('example').onclick=async()=>{$('packet').value=JSON.stringify(await req(null,'/desktop-example'),null,2)};
$('audit').onclick=async()=>{try{let r=await req(JSON.parse($('packet').value),'/desktop-process');$('output').textContent='HOLD · '+r.rows.length+' 项复算 · 禁止放行\n'+JSON.stringify(r.rows,null,2)}catch(e){$('output').textContent=e.message}};
$('exit').onclick=async()=>{if(!busy&&confirm('关闭本机服务？请先保存其他窗口的工作。')){try{await req({},'/desktop-exit');document.body.textContent='服务已停止，可以关闭窗口。';window.close()}catch{err(Error('仍有请求或服务已停止'))}}};
$('q').onkeydown=e=>{if(e.ctrlKey&&e.key==='Enter')run(false)};
