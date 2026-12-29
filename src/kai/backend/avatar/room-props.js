// Original vector artwork. Everything is local, including the blank handset.
export function drawProp(c,f,p,w,h){
  c.save();
  c.translate(w/2+p.x*h/1000,p.y*h/1000);
  c.rotate(p.angle);c.scale(h/1000,h/1000);
  c.globalAlpha=p.alpha;
  c.lineCap="round";c.lineJoin="round";
  const gold="#e7c17f";
  function gradient(x,end,...colors){
    const g=c.createLinearGradient(x,0,end,0);
    colors.forEach((v,i)=>g.addColorStop(i/(colors.length-1),v));
    return g;
  }
  function paint(fill,stroke,width=1){
    if(fill){c.fillStyle=fill;c.fill();}
    if(stroke){c.strokeStyle=stroke;c.lineWidth=width;c.stroke();}
  }
  function path(d,...args){
    const a=new Path2D(d);
    if(args[0]){c.fillStyle=args[0];c.fill(a);}
    if(args[1]){c.strokeStyle=args[1];c.lineWidth=args[2]??1;c.stroke(a);}
  }
  function oval(x,y,rx,ry,...args){
    c.beginPath();c.ellipse(x,y,rx,ry,0,0,Math.PI*2);paint(...args);
  }
  function box(x,y,width,height,r,...args){
    c.beginPath();c.roundRect(x,y,width,height,r);paint(...args);
  }
  function flower(x,y,size){
    c.save();c.translate(x,y);c.scale(size,size);
    for(let i=0;i<5;i++){oval(0,-6,3.3,5,"#f3dfca");c.rotate(Math.PI*.4);}
    oval(0,0,2.8,2.8,gold);c.restore();
  }
  if(f.name==="tea"){
    const glaze=gradient(-62,62,"#366761","#62958a","#81aa97","#629388","#315d5c");
    const handle="M-55 18 C-110 0 -101 66 -44 70";
    path(handle,null,"#294947",16);path(handle,null,"#6e9c90",12);
    path(handle,null,"#c5d6b880",3);
    oval(0,87,40,8,"#335755");
    path("M-64 6 Q-62 75 -36 87 Q0 97 36 87 Q62 75 64 6Z",glaze,"#345652",1.6);
    path("M-62 16 Q0 34 62 16 M-39 82 Q0 94 39 82",null,gold,2);
    oval(0,6,64,8,"#e1dec3",gold,2);
    oval(0,7,59,5,gradient(-55,55,"#714327","#bf8045","#81442b"));
    flower(8,50,1.22);flower(29,42,.49);
    path("M-4 65 Q23 63 38 51",null,gold,1.4);
    for(let i=0;i<2;i++){
      c.save();c.translate(-15+i*32,-5);
      c.globalAlpha*=.26*(1-f.sip);
      const dx=7*Math.sin(f.t*2.6+i);
      path(`M0 0 C${dx} -13 ${-dx} -22 2 -39`,null,"#fff9df",3.4);
      c.restore();
    }
  }else if(f.name==="book"){
    // Rear view of an open clothbound book. Turn a leaf behind the covers.
    const flap=Math.sin(Math.PI*f.turn);
    for(const s of [-1,1]){
      c.save();c.scale(s,1);
      path("M0 24 Q36 -8 155 4 L156 164 L0 190Z","#f0dec0","#a18665",2);
      path("M0 25 Q46 1 154 8 M0 27 Q55 5 154 11",null,"#c7ab84");
      c.restore();
    }
    const corner=144*Math.cos(Math.PI*f.turn);
    path(`M0 27 Q${corner*.55} ${4-52*flap} ${corner} ${8-29*flap} L${corner} 130 L0 174Z`,"#fff1d7","#c6aa86");
    for(const s of [-1,1]){
      c.save();c.scale(s,1);
      path("M0 27 L161 10 L161 174 L0 193Z",
        gradient(0,161,"#382e3a","#77454a","#945853","#7b4545"),"#47303a",2.4);
      path("M12 34 L153 19 L153 166 L12 182Z",null,gold,1.6);
      path("M18 39 L147 25 L147 161 L18 175Z",null,"#d49d66",.8);
      if(s<0){
        c.translate(83,93);c.rotate(-.105);
        oval(0,0,29,39,null,gold,1.3);
        path("M0 26 Q-12 6 3 -22 M-5 6 Q-24 2 -18 -9 Q-8 -6 -5 6 M-3 17 Q13 8 18 -4 Q4 -1 -3 17",gold,gold,1.7);
        flower(2,-17,.85);
      }else flower(84,92,.68);
      c.restore();
    }
    box(-6,26,12,167,4,gradient(-6,6,"#432c37","#754845","#402836"));
    for(const y of [38,46,168,176])box(-6,y,12,2,1,gold);
    path("M-17 190 l-2 25 7 -6 6 5 1 -25Z","#b78650");
  }else if(f.name==="phone"){
    box(-48,0,96,184,14,gradient(-48,48,"#413942","#b68878","#54404a"),"#3a3139",2);
    box(-45,2,90,179,12,gradient(-46,46,"#bd8982","#edc6b8","#deb0a3"),"#f8ddc4",1);
    box(-39,9,37,43,11,"#a87571","#f4cfb1",1);
    for(const [x,y] of [[-27,21],[-15,39]]){
      oval(x,y,9,9,"#312d3a","#e8c2a5",1.7);oval(x,y,5,5,"#191e29");
      oval(x-2,y-2,2,2,"#779799");
    }
    oval(-13,19,3.5,3.5,"#ffe6ac");
    flower(0,88,1.12);flower(14,73,.4);
    box(46,48,2,23,1,"#9a706a");
  }
  c.restore();
}
