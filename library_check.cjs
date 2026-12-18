const fs=require('fs'),assert=require('node:assert/strict')
const src=fs.readFileSync('CircuitCity.html','utf8').split('<script>')[1].split('</script>')[0]
const code='const state={coins:0,stats:{pom:0,flow:0}},save=()=>{},makeId=()=>crypto.randomUUID();'+src.slice(src.indexOf('function studyPrize('),src.indexOf('const makeId='))+src.slice(src.indexOf('function studyPlan('),src.indexOf('function paintPlan('))
const run=new Function('desk','$','persistDesk','fx','toast','view',code+';return {studyPlan,tickStudy,timeLabel,state,studyPrize,resetPlan}')
const d={mode:'pom',minutes:25,rest:5,goal:'review'},x=run(d,()=>({}),()=>{},()=>{},()=>{},'game')
let n=0;
for(let minutes=5;minutes<=180;minutes++)for(let energy=0;energy<3;energy++)for(let env=0;env<3;env++)for(let rest of [1,5,30]){
 let plan=x.studyPlan({minutes,energy,env,rest,mode:'flow'})
 assert.equal(plan.reduce((s,p)=>s+p[1],0),minutes)
 assert.ok(plan.every(p=>p[1]>0&&Number.isInteger(p[1])))
 if(energy===2)assert.ok(plan.every(p=>p[0]!=='獨立練習'||p[1]<=8))
 n++
}
Object.assign(d,{step:0,end:1500000,count:0,total:0})
x.tickStudy(1499000);assert.equal(d.step,0)
x.tickStudy(1500000);assert.equal(d.step,1);assert.equal(d.end,1800000)
assert.equal(x.state.coins,0)
x.tickStudy(1900000);assert.equal(x.state.stats.pom,25);assert.equal(d.total,25);assert.equal(d.count,1);assert.equal(d.end,0)
x.tickStudy(2300000);assert.equal(d.count,1)
x.studyPrize(d);assert.equal(x.state.coins,25)
Object.assign(d,{mode:'flow',minutes:25,energy:2});x.resetPlan();d.end=180000;x.tickStudy(1500000);assert.equal(x.state.coins,49)

new Function(src)
const test=new Function('save','fx','performance','practice','state','score','won','confetti','let pace=0;const br11=()=>0,worn=()=>null;'+src.slice(src.indexOf('const speedBonus='),src.indexOf(',coinBoost='))+';'+src.slice(src.indexOf('function newDummy('),src.indexOf('function monster(')).replace("let blast=0,report='',blow=0,won=0;",'').replace("let slide=0,blast=0,report='',blow=0,won=0;",'')+';return {strike,newDummy,state,total:()=>score,setPace:v=>pace=v}') 
const sim=test(()=>{},()=>{},performance,false,{dummy:{hp:20,cap:520}},0,0,0)
sim.strike(1,false);assert.equal(sim.state.dummy.hp,20)
sim.strike(1,true);assert.equal(sim.state.dummy.hp,10)
sim.strike(2,true);assert.equal(sim.total(),50)
assert.equal(sim.state.dummy.hp,sim.state.dummy.cap)
for(let i=0;i<3000;i++){let a=sim.newDummy();assert.ok(a.hp>=500&&a.hp<=1000&&a.hp===a.cap)}
sim.setPace(1);const before=sim.state.dummy.hp;sim.strike(1,true);assert.equal(sim.state.dummy.hp,before-13)
const trial=test(()=>{},()=>{},performance,true,{dummy:{hp:10,cap:610}},0,0,0)
trial.strike(3,true);assert.equal(trial.state.dummy.hp,10);assert.equal(trial.total(),0)
const free=new Function('view','spots','MAP',src.slice(src.indexOf('function walkArea('),src.indexOf('// 在半格網格上找路'))+';return walkFree')('nest',[[-8],[8]],null)
const items={18:[-2,-1],19:[-2,3],20:[-4,-1],21:[4,-1],6:[6,-1]}
for(let [a,b] of Object.values(items))assert.ok(!free(a,b,items))
for(let j=-80;j<=80;j++)assert.ok(free(j/10,1,items))
assert.equal(x.timeLabel(59999),'01:00')
console.log(n,'plans; study receipts, target HP, break bonus, practice mode, furniture and central lane passed')
