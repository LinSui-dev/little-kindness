export interface BlessingResult { content:string;author:string;rarity:'NORMAL'|'HIDDEN';activityName:string;cardFooter:string;drawnAt:string }
function wrap(ctx:CanvasRenderingContext2D,text:string,width:number){
  const lines:string[]=[]
  for(const paragraph of text.split('\n')){
    let line=''
    for(const char of paragraph){
      if(line && ctx.measureText(line+char).width>width){lines.push(line);line=''}
      line+=char
    }
    lines.push(line)
  }
  return lines
}
export async function makeCard(result:BlessingResult):Promise<string>{
  await document.fonts.ready
  const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d')
  if(!ctx) throw new Error('当前浏览器暂不支持生成图片。')
  const font='"Songti SC","Noto Serif CJK SC","Noto Serif SC","Source Han Serif SC",SimSun,serif'
  const sans='"PingFang SC","Microsoft YaHei",sans-serif'
  ctx.font='48px '+font
  const lines=wrap(ctx,result.content,760)
  ctx.font='30px '+font
  const foot=wrap(ctx,result.cardFooter,760), title=wrap(ctx,result.activityName,760),author=wrap(ctx,'来自 '+result.author,760)
  canvas.width=1080;canvas.height=748+lines.length*80+author.length*48+title.length*48+foot.length*48
  const gold=result.rarity==='HIDDEN', height=canvas.height
  ctx.fillStyle='#ffffff';ctx.fillRect(0,0,1080,height)
  ctx.strokeStyle=gold?'#bc9347':'#e6c6ba';ctx.lineWidth=3
  ctx.beginPath();ctx.roundRect(56,56,968,height-112,40);ctx.stroke()
  ctx.textAlign='center';ctx.fillStyle=gold?'#987127':'#ae7564';ctx.font='26px '+font
  ctx.fillText(gold?'一份闪闪发光的隐藏祝福':'一份来自陌生人的小小善意',540,170)
  ctx.font='80px '+sans;ctx.fillText(gold?'✦':'♡',540,300)
  ctx.textAlign='left';ctx.fillStyle='#503d36';ctx.font='48px '+font
  let y=430
  for(const line of lines){ctx.fillText(line,160,y);y+=80}
  ctx.textAlign='right';ctx.font='28px '+font;ctx.fillStyle='#987b6d';y+=40
  for(const line of author){ctx.fillText(line,920,y);y+=48}
  ctx.textAlign='center';ctx.font='30px '+font;y+=100
  for(const line of title){ctx.fillText(line,540,y);y+=48}
  y+=32;ctx.fillStyle='#9b897e'
  for(const line of foot){ctx.fillText(line,540,y);y+=48}
  ctx.strokeStyle=gold?'#e4d4b4':'#eadfd8';ctx.lineWidth=1
  ctx.beginPath();ctx.moveTo(488,height-180);ctx.lineTo(592,height-180);ctx.stroke()
  ctx.font='18px '+sans;ctx.fillStyle='#aa9b90'
  const credit='POWERED BY',spacing=3
  const creditWidth=ctx.measureText(credit).width+(credit.length-1)*spacing
  let x=(1080-creditWidth)/2
  ctx.textAlign='left'
  for(const letter of credit){ctx.fillText(letter,x,height-138);x+=ctx.measureText(letter).width+spacing}
  ctx.textAlign='center';ctx.font='26px '+font;ctx.fillStyle=gold?'#947c50':'#927f71'
  ctx.fillText('心理健康协会',540,height-94)
  return canvas.toDataURL('image/png')
}
