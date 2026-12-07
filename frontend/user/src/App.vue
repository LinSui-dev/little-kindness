<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { api, ApiError } from './api'
import { makeCard, type BlessingResult } from './card'
import { usePreferences } from './preferences'
import { ChangedParticipation, STORAGE_KEY, readSaved, removeSaved, withParticipationLock, writeSaved, type SavedParticipation as Saved } from './participation'

interface Activity {activityId:string;activityName:string;description:string;organizer:string;status:string;acceptsSubmissions:boolean;minLength:number;maxLength:number;maxAuthorLength:number;filterWords:string[]}
interface Participation {participationId:string;status:'PENDING'|'COMPLETED';result?:BlessingResult}
type Phase='LOADING'|'IDLE'|'SUBMITTING'|'READY'|'DRAWING'|'COMPLETED'
const prefs=usePreferences(),actionBusy=ref(false)
const phase=ref<Phase>('LOADING'),activity=ref<Activity>(),saved=ref<Saved>(),result=ref<BlessingResult>()
const content=ref(''),author=ref(''),anonymous=ref(true),message=ref(''),preview=ref(''),saving=ref(false),online=ref(navigator.onLine),cooldown=ref(0)
const count=computed(()=>Array.from(content.value.normalize('NFKC').trim()).length)
const hasDraft=computed(()=>!!saved.value?.body)
const blocked=computed(()=>!activity.value?.acceptsSubmissions)
const statusLabels:Record<string,string>={NOT_STARTED:'温柔正在准备中',PAUSED:'稍作停留，温柔很快回来',ENDED:'这场祝福交换已结束'}
const statusText=computed(()=>statusLabels[activity.value?.status||''] || '祝福正在补充中')
const busy=computed(()=>actionBusy.value||['SUBMITTING','DRAWING','LOADING'].includes(phase.value))
let cooldownTimer:number|undefined
let restoreInProgress=false,storageChanged=false
function persist(value:Saved){
  writeSaved(value);saved.value=value
}
function forget(){removeSaved(saved.value?.requestId);saved.value=undefined}
function handle(error:unknown){message.value=error instanceof Error?error.message:'暂时无法完成，请稍后再试。'}
function accept(data:Participation){
  if(!saved.value) return
  const updated={...saved.value,participationId:data.participationId,status:data.status}
  delete updated.body
  persist(updated)
  result.value=data.result
  phase.value=data.status==='COMPLETED'?'COMPLETED':'READY'
}
async function restore(){
  if(actionBusy.value || restoreInProgress) return
  restoreInProgress=true
  phase.value='LOADING';message.value=''
  try{
    const initial=document.getElementById('activity-bootstrap')
    if(initial){
      try{activity.value=JSON.parse(initial.textContent||'null') as Activity}
      finally{initial.remove()}
    }else activity.value=await api<Activity>('/activity')
    const value=readSaved()
    if(!value){saved.value=undefined;result.value=undefined;preview.value='';phase.value='IDLE';return}
    if(value.requestId!==saved.value?.requestId)preview.value=''
    saved.value=value
    if(value.activityId!==activity.value.activityId){forget();phase.value='IDLE';message.value='新的祝福交换开始了，可以重新参与。';return}
    if(value.body){content.value=value.body.content;author.value=value.body.author;anonymous.value=value.body.anonymous}
    try {accept(await api<Participation>('/participations/current','GET',undefined,value.token))}
    catch(error){
      if(error instanceof ApiError && error.status===404 && value.body){phase.value='IDLE';message.value='上次提交尚未确认，可以继续原来的提交。'}
      else throw error
    }
  }catch(error){handle(error);phase.value='LOADING'}
  finally{
    restoreInProgress=false
    if(storageChanged){storageChanged=false;void restore()}
  }
}
function credential(){
  const bytes=crypto.getRandomValues(new Uint8Array(32))
  return btoa(String.fromCharCode(...bytes)).replaceAll('+','-').replaceAll('/','_').replace(/=+$/,'')
}
function validate(){
  const a=activity.value!
  if(count.value<a.minLength || count.value>a.maxLength) throw new Error(`请写下 ${a.minLength}–${a.maxLength} 字的祝福。`)
  if(!anonymous.value && Array.from(author.value.normalize('NFKC').trim()).length>a.maxAuthorLength) throw new Error(`昵称最多 ${a.maxAuthorLength} 个字。`)
  const merged=(content.value+'\n'+(anonymous.value?'':author.value)).normalize('NFKC').toLowerCase()
  if(a.filterWords.some(w=>merged.includes(w.toLowerCase()))) throw new Error('祝福或昵称中有暂不适合展示的文字，请调整一下。')
}
async function submitCurrent(){
  if(['SUBMITTING','DRAWING','LOADING'].includes(phase.value) || cooldown.value>0 || !activity.value) return
  message.value=''
  try{
    assertCurrent()
    if(!saved.value?.body){
      validate()
      if(!crypto?.getRandomValues || !crypto?.randomUUID) throw new Error('请使用二维码中的 HTTPS 地址打开页面。')
      const requestId=crypto.randomUUID(),body={activityId:activity.value.activityId,requestId,content:content.value,anonymous:anonymous.value,author:anonymous.value?'':author.value}
      persist({activityId:activity.value.activityId,requestId,token:credential(),status:'SUBMITTING',createdAt:new Date().toISOString(),body})
    }
    phase.value='SUBMITTING'
    accept(await api<Participation>('/participations','POST',saved.value!.body,saved.value!.token))
    content.value=''
  }catch(error){
    if(error instanceof ChangedParticipation)throw error
    handle(error);phase.value='IDLE'
    // These rejections guarantee that this new submission was not committed.
    if(error instanceof ApiError && ['INVALID_CONTENT','INVALID_AUTHOR','SENSITIVE_CONTENT','ACTIVITY_CHANGED','ACTIVITY_NOT_STARTED','ACTIVITY_PAUSED','ACTIVITY_ENDED','STOCK_INSUFFICIENT'].includes(error.code)){
      forget();try{activity.value=await api<Activity>('/activity')}catch{/* Preserve original error. */}
    }
  }
}
async function drawCurrent(){
  if(phase.value!=='READY'||!saved.value) return
  phase.value='DRAWING';message.value=''
  try{
    assertCurrent()
    const data=await api<Participation>('/participations/draw','POST',undefined,saved.value.token)
    // Persist confirmed completion before animation; reload recovers the server result.
    persist({...saved.value,status:data.status})
    result.value=data.result
    if(!prefs.reducedMotion) await new Promise(resolve=>setTimeout(resolve,data.result?.rarity==='HIDDEN'?600:300))
    accept(data)
  }catch(error){if(error instanceof ChangedParticipation)throw error;handle(error);phase.value='READY'}
}
async function startAgain(){
  try{
    assertCurrent()
    forget();result.value=undefined;preview.value='';phase.value='IDLE';message.value=''
    cooldown.value=2
    clearInterval(cooldownTimer)
    cooldownTimer=window.setInterval(()=>{cooldown.value--;if(cooldown.value<=0)clearInterval(cooldownTimer)},1000)
  }catch(error){if(error instanceof ChangedParticipation)throw error;handle(error)}
}
function assertCurrent(){if(readSaved()?.requestId!==saved.value?.requestId)throw new ChangedParticipation()}
async function participate(action:()=>Promise<void>){
  if(busy.value)return
  actionBusy.value=true
  let needsRestore=false
  try{await withParticipationLock(action)}
  catch(error){if(error instanceof ChangedParticipation)needsRestore=true;else handle(error)}
  finally{actionBusy.value=false}
  if(needsRestore||storageChanged){storageChanged=false;await restore()}
}
function submit(){void participate(submitCurrent)}
function openBox(){void participate(drawCurrent)}
function again(){void participate(startAgain)}
async function save(){
  if(!result.value||saving.value)return
  saving.value=true;message.value=''
  try{preview.value=await makeCard(result.value)}catch(error){handle(error)}finally{saving.value=false}
}
function connection(){online.value=navigator.onLine}
function syncStorage(event:StorageEvent){
  if(event.storageArea!==localStorage || (event.key!==STORAGE_KEY&&event.key!==null))return
  if(actionBusy.value||restoreInProgress){storageChanged=true;return}
  void restore()
}
onMounted(()=>{void restore();window.addEventListener('online',connection);window.addEventListener('offline',connection);window.addEventListener('storage',syncStorage)})
onUnmounted(()=>{clearInterval(cooldownTimer);window.removeEventListener('online',connection);window.removeEventListener('offline',connection);window.removeEventListener('storage',syncStorage)})
</script>

<template>
  <div class="mobile-app" :class="{'less-motion':prefs.reducedMotion}">
    <header class="topbar"><a class="brand" href="/" aria-label="祝福交换首页"><span class="brand-flower">✳</span> 小小善意</a><label class="motion-setting"><input v-model="prefs.reducedMotion" type="checkbox">减少动效</label></header>
    <main>
      <div v-if="!online" class="notice" role="status">网络暂时断开了，请保留这个页面，联网后重试。</div>
      <section v-if="phase==='LOADING'" class="loading-stage" aria-live="polite"><div class="small-sun">☀</div><h1>正在接住这份温柔</h1><p>也在为你找回上次的参与记录</p><button v-if="message" class="primary" @click="restore">重新连接</button></section>

      <template v-else-if="phase==='IDLE'||phase==='SUBMITTING'">
        <section class="intro"><span class="eyebrow">A LITTLE KINDNESS, FOR YOU</span><h1>{{ activity?.activityName }}</h1><p>{{ activity?.description }}</p></section>
        <div class="letter-scene" aria-hidden="true"><span class="spark spark-one">✦</span><span class="spark spark-two">✧</span><span class="floating-heart">♡</span><div class="paper-note"><span>愿所有美好</span><span>都与你不期而遇</span><i>♡</i></div><div class="envelope"><div class="envelope-fold"></div><span class="seal">♡</span></div><span class="scene-caption">把一句祝福，寄给还未遇见的你</span></div>
        <section v-if="blocked&&!hasDraft" class="status-card"><span>☁</span><h2>{{ statusText }}</h2><p>感谢你带着善意而来。</p><button class="text-button" @click="restore">刷新活动状态</button></section>
        <form v-else class="write-card" @submit.prevent="submit">
          <div class="section-label"><h2>留下你的祝福</h2><span>让温柔发生</span></div>
          <label class="sr-only" for="blessing">祝福内容</label><textarea id="blessing" v-model="content" :disabled="busy||hasDraft" :maxlength="(activity?.maxLength||200)*2" placeholder="愿你有不期而遇的温暖，也有生生不息的希望……" rows="5"></textarea>
          <div class="input-foot"><span>写给陌生人，也写给自己</span><span :class="{'over-limit':count>(activity?.maxLength||200)}">{{ count }} / {{ activity?.maxLength||200 }}</span></div>
          <div class="anonymous-row"><div><strong>匿名寄出</strong><small>让善意保留一点神秘</small></div><label class="switch"><input v-model="anonymous" :disabled="busy||hasDraft" type="checkbox" aria-label="匿名寄出"><span></span></label></div>
          <label v-if="!anonymous" class="author-label" for="author">你的昵称 <input id="author" v-model="author" :disabled="busy||hasDraft" :maxlength="(activity?.maxAuthorLength||20)*2" placeholder="选填，留空也可以"></label>
          <p v-if="hasDraft" class="draft-hint">为避免重复提交，将继续发送上次保留的原始祝福。</p>
          <button class="primary" type="submit" :disabled="busy||cooldown>0">{{ phase==='SUBMITTING'?'正在寄出祝福…':cooldown>0?`稍等 ${cooldown} 秒`:hasDraft?'继续上次的提交':'寄出祝福，开启盲盒' }}<span aria-hidden="true">♡</span></button>
          <p class="fine-print">每寄出一份祝福，就能接住一份陌生人的善意</p>
        </form>
      </template>

      <section v-else-if="phase==='READY'||phase==='DRAWING'" class="box-stage">
        <span class="eyebrow">GOOD THINGS ARE ON THEIR WAY</span><h1>你的善意，已送达</h1><p>另一份祝福，也正在向你靠近。</p>
        <div class="gift-scene" :class="{'is-opening':phase==='DRAWING','is-gold':result?.rarity==='HIDDEN'&&phase==='DRAWING'}" aria-hidden="true"><span class="orbit orbit-one">✦</span><span class="orbit orbit-two">✧</span><span class="orbit orbit-three">♡</span><div class="gift-bow">୨୧</div><div class="gift-lid"></div><div class="gift-body"><div class="gift-ribbon"></div><span>♡</span></div><div class="gift-shadow"></div></div>
        <span class="pill">一份只属于此刻的祝福</span><button class="primary" :disabled="busy" @click="openBox">{{ phase==='DRAWING'?'正在揭晓这份温柔…':'开启我的祝福' }}</button><p class="fine-print">不着急，属于你的美好不会走丢</p>
      </section>

      <section v-else-if="phase==='COMPLETED'&&result" class="result-stage">
        <span class="eyebrow">SOMEONE IS WISHING YOU WELL</span><h1>这份温柔，送给你</h1><p>世界上有人，正在悄悄祝福你。</p>
        <article class="blessing-card" :class="{'hidden-card':result.rarity==='HIDDEN'}"><div class="card-topline"><span>BLESSING FOR YOU</span><span>{{ result.rarity==='HIDDEN'?'✦ 隐藏祝福':'♡ 温暖祝福' }}</span></div><div class="card-symbol" aria-hidden="true">{{ result.rarity==='HIDDEN'?'✦':'♡' }}</div><p class="received-content">{{ result.content }}</p><p class="received-author">来自 {{ result.author }}</p><div class="card-divider"></div><p class="card-activity">{{ result.activityName }}</p><p class="card-footer">{{ result.cardFooter }}</p></article>
        <button class="primary save-card-button" :disabled="saving||busy" @click="save">{{ saving?'正在装好这份祝福…':'保存这份美好' }}</button><button class="secondary" :disabled="busy" @click="again">{{ busy?'正在准备…':'再寄出一份祝福' }}</button>
      </section>

      <div v-if="message" class="error-message" role="alert">{{ message }}</div>
      <footer class="page-footer"><span class="tiny-heart">♡</span> 愿每一份善意，都能被温柔接住 <p v-if="activity?.organizer && activity.organizer.trim()!=='主办方待填写'">{{ activity.organizer }}</p></footer>
    </main>
    <div v-if="preview" class="image-modal" role="dialog" aria-modal="true" aria-label="祝福图片预览"><div class="image-modal-head"><p>长按图片，保存这份祝福</p><button aria-label="关闭预览" @click="preview=''">×</button></div><img :src="preview" alt="你的祝福卡片，可长按保存"><a :href="preview" download="一份小小的善意.png">下载图片</a><p>微信中请长按图片，选择“保存图片”</p></div>
  </div>
</template>
