(()=>{
const c=document.getElementById('kanso-hero-canvas'),g=c.getContext('2d'), W=1100,H=310, END=19;
const ink='#16191d',blue='#1c5ca8',gold='#ffcb05',word='KansoOS';
const clamp=x=>Math.max(0,Math.min(1,x)),ease=x=>{x=clamp(x);return x*x*(3-2*x)},mix=(a,b,t)=>a+(b-a)*t;
let start=0,raf=0,scale=1,offset=0,last=0;
const foes=[
 ['systemd',1,3.9,310,105,65,38,'#d9c8f6','#7353a3',0],['snapd',1.5,4.8,470,220,49,31,'#f6d8b7','#b56e34',1],['electron',2.1,6.2,810,90,94,62,'#f8bfc8','#b83c59',2],['ads',2.8,7.5,930,220,45,31,'#ffe49a','#b78400',3],['bloatware',3.4,8.7,620,220,76,41,'#d9e6a9','#738c2b',4],['daemons',4,9.8,240,208,60,37,'#dfc7f2','#8050a0',5],['tracker',5,10.9,400,95,57,33,'#f4c5b0','#ba5740',6],['cloud sync',6,12,730,85,80,39,'#c8e4fa','#397bb0',0],['telemetry',7,13,900,180,71,30,'#b9e9df','#268776',1],['forced reboot',8,14.4,550,155,100,48,'#f3bdc0','#a92737',2]];
const font=(s,w=800)=>`${w} ${s}px system-ui,sans-serif`;
function text(s,x,y,size,color=ink){g.font=font(size);g.fillStyle=color;g.textAlign='center';g.textBaseline='middle';g.fillText(s,x,y)}
function line(x,y,X,Y,color,width){g.strokeStyle=color;g.lineWidth=width;g.lineCap='round';g.beginPath();g.moveTo(x,y);g.lineTo(X,Y);g.stroke()}
function sword(x,y,a,l=1){g.save();g.translate(x,y);g.rotate(a);g.scale(l,l);g.fillStyle='#e1eaf4';g.strokeStyle=blue;g.lineWidth=1.6;g.beginPath();g.moveTo(0,-4);g.quadraticCurveTo(75,-3,133,-17);g.quadraticCurveTo(127,-5,103,2);g.lineTo(0,5);g.closePath();g.fill();g.stroke();g.fillStyle=gold;g.fillRect(-5,-11,6,22);g.fillStyle=ink;g.fillRect(-29,-5,24,10);for(let i=-27;i<-8;i+=7)line(i,-4,i+4,4,gold,2);g.restore()}
function shape(f){let [,, ,,,rx,ry,,,kind]=f;g.beginPath();if(kind===1){g.roundRect(-rx,-ry,2*rx,2*ry,ry*.55);return}if(kind===3){g.ellipse(0,0,rx,ry,0,0,Math.PI*2);return}for(let i=0;i<=96;i++){let a=i/96*Math.PI*2,r=kind===2?(i%8<4?1:.78):kind===0? .87+.12*Math.cos(a*7):kind===4?.88+.1*Math.sin(a*5):kind===5?.88+.1*Math.cos(a*3):.9+.09*Math.sin(a*6);let x=Math.cos(a)*rx*r,y=Math.sin(a)*ry*r;i?g.lineTo(x,y):g.moveTo(x,y)}g.closePath()}
function blob(f){let [name,,,,,rx,ry,fill,stroke,kind]=f;shape(f);g.fillStyle=fill;g.fill();g.strokeStyle=stroke;g.lineWidth=2.4;g.stroke();g.save();g.clip();g.globalAlpha*=.22;for(let x=-rx-ry;x<rx+ry;x+=13){if(kind%3===0){for(let y=-ry;y<ry;y+=12){g.fillStyle=stroke;g.beginPath();g.arc(x+(Math.round(y/12)%2)*5,y,2,0,7);g.fill()}}else if(kind%3===1)line(x,-ry,x+ry*2,ry,stroke,2);else {line(x,-ry,x,ry,stroke,1);}}g.restore();text(name,0,1,kind===2?18:16,stroke)}
function location(f,t){let [name,born,hit,x,y]=f,p=ease((t-born)/1.15),side=x<550?-1:1;return [mix(side<0?-110:1210,x,p)+Math.sin((t-hit)*3)*12*(1-ease((t-hit+1)/1)),y+Math.sin((t-hit)*4)*8*(1-ease((t-hit+1)/1))]}
function enemy(f,t,i){let [name,born,hit,x,y,rx,ry]=f;if(t<born||t>hit+1.5)return;let [X,Y]=location(f,Math.min(t,hit)),d=t-hit,a=i%2?-.8:.7; if(d<0){g.save();g.translate(X,Y);g.rotate(.07*Math.sin(t*3+i));blob(f);g.restore();return}for(let side of [-1,1]){g.save();g.globalAlpha=1-ease((d-.45)/1.05);g.translate(X+side*Math.cos(a+Math.PI/2)*d*100,Y+side*Math.sin(a+Math.PI/2)*d*100+d*d*150);g.rotate(side*d*2);g.rotate(a);g.beginPath();g.rect(-200,side<0?-200:0,400,200);g.clip();g.rotate(-a);blob(f);g.restore()}if(d<.5){for(let j=0;j<12;j++){let a=j*2.399+i,dist=15+d*(90+j*8);g.globalAlpha=1-d/.5;line(X+Math.cos(a)*dist,Y+Math.sin(a)*dist,X+Math.cos(a)*(dist+10),Y+Math.sin(a)*(dist+10),gold,2)}g.globalAlpha=1}}
// Seven real glyphs: O=head, K=torso, a/n=arms, s=hip, o/S=legs.
function pose(t){let x=150,y=177,ang=-.55,run=0;for(let i=0;i<foes.length;i++){let f=foes[i],h=f[2],a=i%2?-.8:.7,tx=f[3]-65,ty=f[4]+15,prev=i?foes[i-1][2]:2.6;let p=ease((t-prev)/(h-prev-.09));if(t>=prev){x=mix(x,tx,p);y=mix(y,ty,p);run=Math.sin(Math.PI*p);ang=a-1.25+2.5*ease((t-h+.23)/.45)}}if(t>14.7){let p=ease((t-14.7)/1.2);x=mix(x,550,p);y=mix(y,153,p);ang=mix(ang,0,p);run=0}return {x,y,ang,run}}
function bubble(s,x,y,kind=0){g.font=font(19,700);let w=g.measureText(s).width+36;x=Math.max(w/2+10,Math.min(W-w/2-10,x));g.fillStyle='#fff';g.strokeStyle=ink;g.lineWidth=2;g.beginPath();g.roundRect(x-w/2,y-22,w,44,kind?5:18);g.fill();g.stroke();g.beginPath();g.moveTo(x-15,y+22);g.lineTo(x-23,y+35);g.lineTo(x+4,y+22);g.fill();line(x-15,y+22,x-23,y+35,ink,2);line(x-23,y+35,x+4,y+22,ink,2);text(s,x,y,19)}
function frame(t){g.clearRect(0,0,W,H);line(25,292,1075,292,'#e4e4dd',1);for(let i=0;i<foes.length;i++)enemy(foes[i],t,i);let {x,y,ang,run}=pose(t),m=ease((t-16)/1.65),bob=Math.sin(t*23)*run*10;
let glyphs=[[0,0,-10,47,-.1],[1,-24,-15,31,-.7],[2,24,-15,31,.65],[3,0,21,31,0],[4,-17,47+bob,37,-.45-bob*.035],[5,0,-54,62,0],[6,20,48-bob,38,.45+bob*.035]];
g.save();g.globalAlpha=1-m;g.fillStyle='#e9e9e5';g.beginPath();g.ellipse(x,Math.min(288,y+82),39,6,0,0,7);g.fill();g.restore();
// Afterimages only during strikes.
for(let i=0;i<foes.length;i++){let d=t-foes[i][2];if(d>-.24&&d<.34){g.save();g.globalAlpha=.42*(1-Math.abs(d-.05)/.4);g.strokeStyle=blue;g.lineWidth=8;g.beginPath();g.arc(x+32,y-15,113,ang-1.2,ang);g.stroke();g.restore()}}
g.font=font(68);let widths=[...word].map(ch=>g.measureText(ch).width),total=widths.reduce((a,b)=>a+b,0),cursor=550-total/2;
for(let [i,dx,dy,size,rot] of glyphs){let target=cursor+widths[i]/2;cursor+=widths[i];g.save();g.translate(mix(x+dx,target,m),mix(y+dy,128,m));g.rotate(rot*(1-m));text(word[i],0,0,mix(size,68,m),i>=5?blue:ink);g.restore()}
if(m<1){g.save();g.globalAlpha=1-m;line(x-23,y-65,x+23,y-65,blue,9);line(x-22,y-65,x-48-run*15,y-58+Math.sin(t*10)*5,blue,6);line(x-12,y-50,x-3,y-46,ink,3);line(x+12,y-50,x+3,y-46,ink,3);g.restore()}
sword(mix(x+32,550-total/2+17,m),mix(y-12,177,m),mix(ang,0,m),mix(.92,(total-17)/133,m));
if(t<2.7)bubble('Here comes the bloat.',x+145,55);else if(t>5&&t<5.8)bubble('Seriously?',x,32,1);else if(t>13.2&&t<13.9)bubble('One more thing…',x,35,1);
if(t>17.3){g.save();g.globalAlpha=ease((t-17.3)/.9);g.fillStyle=gold;g.beginPath();g.roundRect(337,217,426,39,5);g.fill();text('No bullshit. No filler. All OS.',550,237,22);g.restore()}}
function render(t){let r=c.getBoundingClientRect(),dpr=window.devicePixelRatio||1;g.setTransform(dpr*scale,0,0,dpr*scale,dpr*offset,0);g.clearRect(-offset/scale,0,r.width/scale,H/scale);frame(t)}
function resize(){let r=c.getBoundingClientRect(),d=window.devicePixelRatio||1;c.width=Math.round(r.width*d);c.height=Math.round(r.height*d);scale=Math.min(r.width/W,r.height/H);offset=(r.width-W*scale)/2;render(last)}
function tick(ts){last=Math.min(END,(ts-start)/1000);render(last);raf=last<END?requestAnimationFrame(tick):0}
function replay(){cancelAnimationFrame(raf);start=performance.now();last=0;raf=requestAnimationFrame(tick)}
window.addEventListener('resize',resize);document.getElementById('replay-intro')?.addEventListener('click',replay);resize();if(matchMedia('(prefers-reduced-motion: reduce)').matches){last=END;render(last)}else replay();
})();
