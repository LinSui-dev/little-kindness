<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, download, request, session } from './api'

type Row=Record<string,any>
const labels:Record<string,string>={NOT_STARTED:'未开始',RUNNING:'进行中',PAUSED:'已暂停',ENDED:'已结束',NORMAL:'普通款',HIDDEN:'隐藏款',AVAILABLE:'可抽取',DRAWN:'已抽取',REMOVED:'已移除',USER:'用户提交',IMPORT:'批量导入',MANUAL:'手动添加',PENDING:'待兑现',COMPLETED:'已完成'}
const menus=[['overview','活动概览','◷'],['pool','奖池管理','◇'],['imports','批量导入','⊕'],['records','参与与抽奖记录','▤'],['content','内容管理','☷'],['config','活动配置','⚙'],['qr','活动二维码','▦'],['data','数据与备份','▱'],['logs','操作日志','≡']]
const current=ref('overview'),loading=ref(false),mutating=ref(false),connectionError=ref(''),stats=ref<Row>({}),cfg=reactive<Row>({}),items=ref<Row[]>([]),total=ref(0),selection=ref<Row[]>([])
const page=ref(1),pageSize=ref(20),filters=reactive({keyword:'',rarity:'',source:'',status:'',sort:'id',order:'desc'}),recordDates=ref<[string,string]|null>(null)
const words=ref<Row[]>([]),newWord=ref(''),editVisible=ref(false),editId=ref<number>(),editingUser=ref(false),form=reactive({content:'',author:'',rarity:'NORMAL'})
const importTab=ref('text'),importText=ref(''),importAuthor=ref(''),importRarity=ref('NORMAL'),excelFile=ref<File>(),preview=ref<Row>(),previewPage=ref(1),qrUrl=ref('')
const resetVisible=ref(false),resetName=ref(''),forceReset=ref(false),acknowledge=ref(false),resetConfirmed=ref(false),exportKind=ref('all')
let timer:number|undefined
let loadRevision=0
const title=computed(()=>menus.find(m=>m[0]===current.value)?.[1]||'活动管理')
const statCards=computed(()=>[
  ['累计参与',stats.value.participations,'次'],['完成抽奖',stats.value.completed,'次'],['待兑现机会',stats.value.pending,'次'],
  ['可用祝福',stats.value.available,'条'],['普通款剩余',stats.value.normal,'条'],['隐藏款剩余',stats.value.hidden,'条'],
  ['安全余量',stats.value.reserve,'条'],['用户贡献',stats.value.contributions,'条']
])
const previewItems=computed(()=>preview.value?.items?.slice((previewPage.value-1)*20,previewPage.value*20)||[])
const runtime=computed(()=>{const seconds=stats.value.runtimeSeconds||0;return `${Math.floor(seconds/3600)} 小时 ${Math.floor(seconds%3600/60)} 分钟`})
const label=(value:string)=>labels[value]||value||'—'
const date=(value:string)=>value?new Date(value).toLocaleString('zh-CN',{hour12:false}):'—'
function query(){
  const q=new URLSearchParams({page:String(page.value),pageSize:String(pageSize.value),keyword:filters.keyword,status:filters.status})
  if(current.value==='records'){
    q.set('rarity',filters.rarity)
    if(recordDates.value){q.set('start',new Date(recordDates.value[0]).toISOString());q.set('end',new Date(recordDates.value[1]).toISOString())}
  }else for(const key of ['rarity','source','sort','order'] as const)q.set(key,filters[key])
  return q
}
async function act(work:()=>Promise<unknown>,success=''){
  if(mutating.value)return
  mutating.value=true
  try{await work();if(success)ElMessage.success(success)}catch(error){ElMessage.error(error instanceof Error?error.message:'操作失败，请重试。')}finally{mutating.value=false}
}
async function load(){
  const revision=++loadRevision,view=current.value,params=query().toString()
  loading.value=true
  try{
    const listed=['pool','content','records','logs'].includes(view)
    const endpoint=view==='records'?'/participations':view==='logs'?'/operation-logs':'/blessings'
    const [list,configuration,wordList,dashboard]=await Promise.all([
      listed?api(endpoint+'?'+params):undefined,
      ['config','data','qr','overview'].includes(view)?api('/config'):undefined,
      ['config','content'].includes(view)?api('/sensitive-words'):undefined,
      ['overview','data'].includes(view)?api('/dashboard'):undefined
    ])
    if(revision!==loadRevision || view!==current.value)return
    if(list){items.value=list.items;total.value=list.total}
    if(configuration)Object.assign(cfg,configuration)
    if(wordList)words.value=wordList.items
    if(dashboard)stats.value=dashboard
    if(view==='qr')await refreshQr(revision)
    connectionError.value=''
  }catch(error){if(revision===loadRevision){connectionError.value=error instanceof Error?error.message:'无法连接后台。';ElMessage.error(connectionError.value)}}finally{if(revision===loadRevision)loading.value=false}
}
function search(){page.value=1;void load()}
async function refreshQr(revision:number){
  if(qrUrl.value)URL.revokeObjectURL(qrUrl.value)
  qrUrl.value=''
  if(cfg.public_url){
    const blob=await (await request('/qrcode')).blob()
    if(revision===loadRevision&&current.value==='qr')qrUrl.value=URL.createObjectURL(blob)
  }
}
function openEdit(row?:Row){
  editId.value=row?.id;editingUser.value=row?.source==='USER'
  Object.assign(form,{content:row?.content||'',author:row?.author||'',rarity:row?.rarity||'NORMAL'})
  editVisible.value=true
}
async function saveBlessing(){
  await act(async()=>{
    await api(editId.value?'/blessings/'+editId.value:'/blessings',editId.value?'PATCH':'POST',editingUser.value?{rarity:form.rarity}:{...form})
    editVisible.value=false;await load()
  },'祝福已保存')
}
async function remove(rows:Row[]){
  try{await ElMessageBox.confirm(`将移除 ${rows.length} 条未抽取祝福；历史保留，已有机会仍受库存保护。`,'确认移除',{confirmButtonText:'移除',cancelButtonText:'取消',type:'warning'})}catch{return}
  await act(async()=>{await api('/blessings/batch-delete','POST',{ids:rows.map(r=>r.id)});await load()},'已移除')
}
async function transition(action:string){
  const name:Record<string,string>={start:'开始活动',pause:'暂停新提交',resume:'恢复活动',end:'结束活动'}
  try{await ElMessageBox.confirm(action==='end'?'结束后不能直接重新开始；已有机会仍可兑现。':'确认'+name[action]+'？',name[action],{confirmButtonText:'确认',cancelButtonText:'取消',type:'warning'})}catch{return}
  await act(async()=>{const data=await api('/activity/'+action,'POST');Object.assign(cfg,data);if(data.backupWarning)ElMessage.warning({message:data.backupWarning,duration:10000});stats.value=await api('/dashboard')},'状态已更新')
}
function chooseExcel(event:Event){excelFile.value=(event.target as HTMLInputElement).files?.[0];preview.value=undefined}
async function previewImport(){
  await act(async()=>{
    if(importTab.value==='text')preview.value=await api('/imports/text/preview','POST',{text:importText.value,author:importAuthor.value,rarity:importRarity.value})
    else{
      if(!excelFile.value)throw new Error('请先选择 .xlsx 文件。')
      const body=new FormData();body.append('file',excelFile.value);preview.value=await api('/imports/excel/preview','POST',body)
    }
    previewPage.value=1
  })
}
async function commitImport(){
  if(!preview.value)return
  try{await ElMessageBox.confirm(`将仅导入有效行；无效行会跳过，重复文本允许保留。确认时会按当前配置重新校验。`,'确认导入',{confirmButtonText:'导入有效行',cancelButtonText:'取消'})}catch{return}
  await act(async()=>{
    const data=await api('/imports/commit','POST',{batchId:preview.value!.batchId})
    ElMessage.success(`成功导入 ${data.imported} 条，跳过 ${data.invalid} 条。`);preview.value=undefined
  })
}
async function saveConfig(){
  await act(async()=>{
    const values:Row={}
    for(const key of ['activity_name','description','organizer','card_footer','public_url','min_length','max_length','max_author_length','min_start_stock','warning_stock'])values[key]=cfg[key]
    Object.assign(cfg,await api('/config','PATCH',values))
  },'配置已保存并立即生效')
}
async function addWord(){await act(async()=>{await api('/sensitive-words','POST',{word:newWord.value});newWord.value='';words.value=(await api('/sensitive-words')).items},'敏感词已添加')}
async function removeWord(id:number){await act(async()=>{await api('/sensitive-words/'+id,'DELETE');words.value=(await api('/sensitive-words')).items})}
async function prepareReset(){await load();resetName.value='';forceReset.value=false;acknowledge.value=false;resetConfirmed.value=false;resetVisible.value=true}
async function doReset(){
  if(!resetConfirmed.value ||resetName.value!==cfg.activity_name){ElMessage.error('请正确输入活动名称并勾选确认。');return}
  if(stats.value.pending && (!forceReset.value||!acknowledge.value)){ElMessage.error('请明确确认未兑现机会将失效。');return}
  try{await ElMessageBox.confirm(`即将清空当前活动业务数据${stats.value.pending?`并使 ${stats.value.pending} 个机会失效`:''}。系统先备份，备份失败不会重置。`,'最后确认',{type:'warning',confirmButtonText:'备份并重置',cancelButtonText:'取消'})}catch{return}
  await act(async()=>{
    const data=await api('/activity/reset','POST',{activityId:cfg.activity_id,confirmName:resetName.value,force:forceReset.value,acknowledgeLostOpportunities:acknowledge.value})
    resetVisible.value=false;await load();ElMessage.success('已重置，备份文件：'+data.backup)
  })
}
watch(current,()=>{page.value=1;items.value=[];selection.value=[];Object.assign(filters,{keyword:'',rarity:'',source:'',status:'',sort:'id',order:'desc'});recordDates.value=null;void load()})
watch(importTab,()=>{preview.value=undefined})
onMounted(async()=>{
  try{await session();await load()}catch(error){connectionError.value='无法建立管理会话，请刷新页面。'}
  timer=window.setInterval(async()=>{
    if(current.value==='overview'&&!document.hidden&&!mutating.value){try{stats.value=await api('/dashboard');connectionError.value=''}catch{connectionError.value='统计连接中断，正在等待重连。'}}
  },3000)
})
onUnmounted(()=>{clearInterval(timer);if(qrUrl.value)URL.revokeObjectURL(qrUrl.value)})
</script>

<template>
  <el-container class="admin-shell">
    <el-aside width="230px"><div class="admin-brand"><span>✳</span><div>小小善意<small>祝福交换 · 活动管理</small></div></div><el-menu :default-active="current" @select="(key:string)=>current=key"><el-menu-item v-for="menu in menus" :key="menu[0]" :index="menu[0]"><span class="menu-symbol">{{ menu[2] }}</span>{{ menu[1] }}</el-menu-item></el-menu><div class="sidebar-footer">仅本机访问<br>把温柔，传给下一个人。</div></el-aside>
    <el-container><el-header><div><h1>{{ title }}</h1><p>管理每一份善意，让交换有序发生。</p></div><div class="header-actions"><span class="local-badge">本机管理</span><el-button @click="load" :loading="loading">刷新</el-button></div></el-header>
      <el-main v-loading="loading">
        <el-alert v-if="connectionError" :title="connectionError" type="error" :closable="false" class="space-bottom"/>
        <template v-if="current==='overview'">
          <div class="activity-banner"><div><span class="muted-label">当前活动</span><h2>{{ cfg.activity_name }}</h2><p>{{ cfg.description }}</p></div><el-tag size="large" :type="stats.status==='RUNNING'?'success':'info'">{{ label(stats.status) }}</el-tag></div>
          <el-alert v-if="stats.warning" :title="`安全余量为 ${stats.reserve} 条，低于预警值 ${cfg.warning_stock} 条，请补充奖池。`" type="warning" show-icon :closable="false" class="space-bottom"/>
          <div class="stats-grid"><div v-for="card in statCards" :key="String(card[0])" class="stat-card"><span>{{ card[0] }}</span><strong>{{ card[1]??'—' }}<small>{{ card[2] }}</small></strong></div></div>
          <div class="two-columns"><section class="panel"><h2>活动控制</h2><p class="panel-help">暂停或结束只阻止新提交，已有机会仍可继续兑现。</p><div class="button-row"><el-button v-if="cfg.status==='NOT_STARTED'" type="primary" :loading="mutating" @click="transition('start')">开始活动</el-button><el-button v-if="cfg.status==='RUNNING'" :loading="mutating" @click="transition('pause')">暂停新提交</el-button><el-button v-if="cfg.status==='PAUSED'" type="primary" :loading="mutating" @click="transition('resume')">恢复活动</el-button><el-button v-if="['RUNNING','PAUSED'].includes(cfg.status)" type="danger" plain :loading="mutating" @click="transition('end')">结束活动</el-button><el-button v-if="cfg.status==='ENDED'" @click="current='data'">前往数据管理重置</el-button></div></section><section class="panel"><h2>运行信息</h2><dl><dt>运行时长</dt><dd>{{ runtime }}</dd><dt>隐藏款已抽取</dt><dd>{{ stats.hiddenDrawn||0 }} 次</dd><dt>最低启动库存</dt><dd>{{ cfg.min_start_stock }} 条</dd><dt>统计更新</dt><dd>每 3 秒</dd></dl></section></div>
          <section class="panel space-top"><h2>活动准备</h2><p class="panel-help">先填写活动配置并导入正式祝福，再启动活动。公网地址变化后需更新配置与二维码。</p><div class="button-row"><el-button @click="current='config'">活动配置</el-button><el-button @click="current='imports'">导入祝福</el-button><el-button @click="current='qr'">生成二维码</el-button></div></section>
        </template>

        <template v-if="current==='pool'||current==='content'">
          <el-alert v-if="current==='content'" title="可移除未抽取的不当内容；用户原始祝福与署名不可修改，已抽取结果不可撤回。" type="info" :closable="false" class="space-bottom"/>
          <section class="panel"><div class="toolbar"><el-input v-model="filters.keyword" placeholder="搜索内容或赠送者" clearable class="search-input" @keyup.enter="search"/><el-select v-model="filters.rarity" placeholder="全部类型" clearable @change="search"><el-option label="普通款" value="NORMAL"/><el-option label="隐藏款" value="HIDDEN"/></el-select><el-select v-model="filters.source" placeholder="全部来源" clearable @change="search"><el-option v-for="value in ['USER','IMPORT','MANUAL']" :key="value" :label="label(value)" :value="value"/></el-select><el-select v-model="filters.status" placeholder="全部状态" clearable @change="search"><el-option v-for="value in ['AVAILABLE','DRAWN','REMOVED']" :key="value" :label="label(value)" :value="value"/></el-select><el-button @click="search">查询</el-button></div>
            <div class="toolbar"><el-button type="primary" @click="openEdit()">新增祝福</el-button><el-button @click="current='imports'">批量导入</el-button><el-button type="danger" plain :disabled="!selection.length||mutating" @click="remove(selection)">移除所选 {{ selection.length||'' }}</el-button><el-select v-model="filters.sort" placeholder="排序字段" @change="search"><el-option label="按 ID" value="id"/><el-option label="按创建时间" value="created_at"/><el-option label="按抽取时间" value="drawn_at"/></el-select><el-select v-model="filters.order" @change="search"><el-option label="降序" value="desc"/><el-option label="升序" value="asc"/></el-select></div>
            <el-table :data="items" row-key="id" @selection-change="(rows:Row[])=>selection=rows"><el-table-column type="selection" width="45" :selectable="(row:Row)=>row.status==='AVAILABLE'"/><el-table-column prop="id" label="ID" width="70"/><el-table-column prop="content" label="祝福内容" min-width="260" show-overflow-tooltip/><el-table-column prop="author" label="赠送者" width="135" show-overflow-tooltip/><el-table-column label="类型" width="100"><template #default="{row}"><el-tag :type="row.rarity==='HIDDEN'?'warning':'info'">{{ label(row.rarity) }}</el-tag></template></el-table-column><el-table-column label="来源" width="110"><template #default="{row}">{{ label(row.source) }}</template></el-table-column><el-table-column label="状态" width="100"><template #default="{row}">{{ label(row.status) }}</template></el-table-column><el-table-column label="创建时间" min-width="170"><template #default="{row}">{{ date(row.created_at) }}</template></el-table-column><el-table-column label="抽取时间" min-width="170"><template #default="{row}">{{ date(row.drawn_at) }}</template></el-table-column><el-table-column label="操作" fixed="right" width="145"><template #default="{row}"><el-button link type="primary" :disabled="row.status!=='AVAILABLE'" @click="openEdit(row)">{{ row.source==='USER'?'调整类型':'编辑' }}</el-button><el-button link type="danger" :disabled="row.status!=='AVAILABLE'||mutating" @click="remove([row])">移除</el-button></template></el-table-column></el-table>
          </section>
          <section v-if="current==='content'" class="panel space-top"><h2>敏感词</h2><p class="panel-help">对祝福与昵称做基础文本匹配；不能替代现场巡查。</p><div class="toolbar"><el-input v-model="newWord" maxlength="100" placeholder="输入敏感词" class="search-input" @keyup.enter="addWord"/><el-button :loading="mutating" @click="addWord">添加</el-button></div><div class="word-list"><el-tag v-for="word in words" :key="word.id" closable @close="removeWord(word.id)">{{ word.word }}</el-tag><el-empty v-if="!words.length" description="尚未配置敏感词" :image-size="60"/></div></section>
        </template>

        <template v-if="current==='imports'">
          <section class="panel"><h2>批量导入祝福</h2><p class="panel-help">先预览，后确认。每批最多 5000 条；重复文本允许存在，无效行将跳过。</p><el-tabs v-model="importTab"><el-tab-pane label="多行文本" name="text"><el-input v-model="importText" type="textarea" :rows="10" placeholder="每个非空行是一条祝福。请粘贴正式祝福内容。"/><div class="toolbar space-top"><el-select v-model="importRarity"><el-option label="普通款" value="NORMAL"/><el-option label="隐藏款" value="HIDDEN"/></el-select><el-input v-model="importAuthor" placeholder="统一赠送者，留空匿名" class="search-input"/></div></el-tab-pane><el-tab-pane label="Excel 文件" name="excel"><div class="upload-box"><h3>选择 .xlsx 文件</h3><p>最大 5MB，字段：祝福内容、祝福类型、赠送者。</p><input type="file" accept=".xlsx" @change="chooseExcel"><el-button @click="act(()=>download('/imports/template','祝福导入模板.xlsx'))">下载导入模板</el-button></div></el-tab-pane></el-tabs><el-button type="primary" :loading="mutating" @click="previewImport">预览导入数据</el-button></section>
          <section v-if="preview" class="panel space-top"><div class="panel-title"><h2>导入预览</h2><div><el-tag type="success">有效 {{ preview.valid }}</el-tag> <el-tag type="danger">无效 {{ preview.invalid }}</el-tag></div></div><p class="panel-help">预览 30 分钟内有效；确认时会按最新活动配置重新校验。</p><el-table :data="previewItems"><el-table-column prop="row" label="原始行" width="80"/><el-table-column prop="content" label="祝福内容" min-width="260" show-overflow-tooltip/><el-table-column prop="author" label="赠送者" width="130"/><el-table-column label="类型" width="100"><template #default="{row}">{{ label(row.rarity) }}</template></el-table-column><el-table-column label="校验结果" min-width="200"><template #default="{row}"><el-tag v-if="row.valid" type="success">有效</el-tag><span v-else class="error-text">{{ row.error }}</span><el-tag v-if="row.duplicate" type="warning">文本重复，可导入</el-tag></template></el-table-column></el-table><el-pagination v-model:current-page="previewPage" :total="preview.total" :page-size="20" layout="total, prev, pager, next" class="pagination"/><el-button type="primary" :disabled="!preview.valid" :loading="mutating" @click="commitImport">确认导入有效行</el-button></section>
        </template>

        <section v-if="current==='records'" class="panel"><div class="toolbar"><el-input v-model="filters.keyword" placeholder="搜索提交祝福、抽取结果或署名" clearable class="search-input" @keyup.enter="search"/><el-select v-model="filters.status" placeholder="全部状态" clearable @change="search"><el-option label="待兑现" value="PENDING"/><el-option label="已完成" value="COMPLETED"/></el-select><el-select v-model="filters.rarity" placeholder="全部结果类型" clearable @change="search"><el-option label="普通款" value="NORMAL"/><el-option label="隐藏款" value="HIDDEN"/></el-select><el-button @click="search">查询</el-button><el-button @click="act(()=>download('/exports/records','抽奖记录.xlsx'))">导出全部记录</el-button></div><div class="toolbar"><el-date-picker v-model="recordDates" type="datetimerange" start-placeholder="提交开始时间" end-placeholder="提交结束时间" @change="search"/></div><el-table :data="items"><el-table-column prop="id" label="参与 ID" width="150" show-overflow-tooltip/><el-table-column prop="submitted_content" label="提交祝福" min-width="240" show-overflow-tooltip/><el-table-column prop="submitted_author" label="提交署名" width="130"/><el-table-column prop="result_content" label="抽取结果" min-width="240" show-overflow-tooltip/><el-table-column prop="result_author" label="结果赠送者" width="130"/><el-table-column label="结果类型" width="100"><template #default="{row}">{{ label(row.rarity) }}</template></el-table-column><el-table-column label="状态" width="100"><template #default="{row}">{{ label(row.status) }}</template></el-table-column><el-table-column label="提交时间" width="175"><template #default="{row}">{{ date(row.created_at) }}</template></el-table-column><el-table-column label="完成时间" width="175"><template #default="{row}">{{ date(row.completed_at) }}</template></el-table-column></el-table></section>

        <section v-if="current==='config'" class="panel config-panel"><h2>活动配置</h2><p class="panel-help">保存后立即生效，已抽取结果的快照保持不变。</p><el-form label-position="top" @submit.prevent="saveConfig"><el-form-item label="活动名称"><el-input v-model="cfg.activity_name" maxlength="100"/></el-form-item><el-form-item label="活动介绍"><el-input v-model="cfg.description" type="textarea" :rows="3" maxlength="2000"/></el-form-item><el-form-item label="主办方"><el-input v-model="cfg.organizer" maxlength="100"/></el-form-item><div class="two-columns"><el-form-item label="最少字数"><el-input-number v-model="cfg.min_length" :min="1" :max="2000"/></el-form-item><el-form-item label="最多字数"><el-input-number v-model="cfg.max_length" :min="1" :max="2000"/></el-form-item><el-form-item label="昵称最大字数"><el-input-number v-model="cfg.max_author_length" :min="1" :max="100"/></el-form-item><el-form-item label="最低启动库存"><el-input-number v-model="cfg.min_start_stock" :min="1" :max="100000"/></el-form-item><el-form-item label="安全余量预警值"><el-input-number v-model="cfg.warning_stock" :min="1" :max="100000"/></el-form-item></div><el-form-item label="公网用户端 HTTPS 地址"><el-input v-model="cfg.public_url" placeholder="https://example.trycloudflare.com"/><span class="field-help">隧道地址改变后更新此处，并重新生成二维码。</span></el-form-item><el-form-item label="卡片底部文案"><el-input v-model="cfg.card_footer" type="textarea" :rows="2" maxlength="300"/></el-form-item><el-button type="primary" native-type="submit" :loading="mutating">保存配置</el-button></el-form></section>

        <section v-if="current==='qr'" class="panel qr-panel"><h2>把善意的入口，分享出去</h2><p class="panel-help">请使用手机微信扫码验证后，再印刷或分发二维码。</p><template v-if="qrUrl"><img class="qr-image" :src="qrUrl" alt="活动用户端二维码"><p class="public-url">{{ cfg.public_url }}</p><el-button type="primary" @click="act(()=>download('/qrcode','活动二维码.png'))">下载 PNG 二维码</el-button><el-alert title="免费临时隧道重建后地址会变化；旧二维码将无法继续使用。" type="warning" :closable="false" class="space-top"/></template><el-empty v-else description="请先启动隧道，并在活动配置中填写 HTTPS 公网地址"><el-button type="primary" @click="current='config'">填写公网地址</el-button></el-empty></section>

        <template v-if="current==='data'"><div class="two-columns"><section class="panel"><h2>导出 Excel 数据</h2><p class="panel-help">导出当前活动数据，不包含参与凭证。</p><el-select v-model="exportKind"><el-option v-for="entry in [['all','全部祝福'],['remaining','剩余奖池'],['contributions','用户贡献'],['records','抽奖记录'],['statistics','活动统计']]" :key="entry[0]" :value="entry[0]" :label="entry[1]"/></el-select><el-button class="space-top" type="primary" :loading="mutating" @click="act(()=>download('/exports/'+exportKind,'祝福数据-'+exportKind+'.xlsx'))">导出所选数据</el-button></section><section class="panel"><h2>完整数据库备份</h2><p class="panel-help">备份保存在本机 data/backups，同时下载一份 SQLite 文件。每 10 分钟自动备份；恢复需停止两个服务。</p><el-button type="primary" :loading="mutating" @click="act(()=>download('/backups','祝福数据库备份.sqlite3','POST'),'备份已保存')">备份并下载</el-button></section></div><section class="panel danger-panel space-top"><h2>重置当前活动</h2><p class="panel-help">清空祝福、参与与抽奖记录，保留配置和敏感词，生成新的活动 ID。重置前自动完整备份。</p><el-alert v-if="stats.pending" :title="`仍有 ${stats.pending} 个未兑现机会。强制重置将使其失效。`" type="warning" :closable="false" class="space-bottom"/><el-button type="danger" plain :disabled="cfg.status!=='ENDED'" @click="prepareReset">重置活动</el-button><span v-if="cfg.status!=='ENDED'" class="inline-help">请先结束活动。</span></section></template>

        <section v-if="current==='logs'" class="panel"><el-table :data="items"><el-table-column prop="id" label="ID" width="80"/><el-table-column prop="action" label="操作" width="220"/><el-table-column prop="target_id" label="目标" min-width="180" show-overflow-tooltip/><el-table-column prop="detail" label="详情" min-width="280" show-overflow-tooltip/><el-table-column label="时间" width="190"><template #default="{row}">{{ date(row.created_at) }}</template></el-table-column></el-table></section>
        <el-pagination v-if="['pool','content','records','logs'].includes(current)" v-model:current-page="page" v-model:page-size="pageSize" :total="total" :page-sizes="[20,50,100]" layout="total, sizes, prev, pager, next" class="pagination" @current-change="load" @size-change="search"/>
      </el-main>
    </el-container>
  </el-container>

  <el-dialog v-model="editVisible" :title="editId?'编辑未抽取祝福':'新增祝福'" width="560px" :close-on-click-modal="false"><el-alert v-if="editingUser" title="用户原始内容和署名不可修改，仅可调整未抽取祝福的类型。" type="info" :closable="false" class="space-bottom"/><el-form label-position="top"><el-form-item label="祝福内容"><el-input v-model="form.content" type="textarea" :rows="5" :disabled="editingUser"/></el-form-item><el-form-item label="赠送者（留空匿名）"><el-input v-model="form.author" :disabled="editingUser"/></el-form-item><el-form-item label="祝福类型"><el-select v-model="form.rarity"><el-option label="普通款" value="NORMAL"/><el-option label="隐藏款" value="HIDDEN"/></el-select></el-form-item></el-form><template #footer><el-button @click="editVisible=false">取消</el-button><el-button type="primary" :loading="mutating" @click="saveBlessing">保存</el-button></template></el-dialog>
  <el-dialog v-model="resetVisible" title="确认重置活动" width="580px" :close-on-click-modal="false"><el-alert title="此操作将清空当前活动业务数据，并使旧活动凭证失效。" type="warning" :closable="false"/><p class="panel-help">请输入活动名称：<strong>{{ cfg.activity_name }}</strong></p><el-input v-model="resetName" placeholder="完整输入活动名称"/><el-checkbox v-if="stats.pending" v-model="forceReset" class="space-top">启用强制重置</el-checkbox><el-checkbox v-if="stats.pending" v-model="acknowledge">我已知晓，{{ stats.pending }} 个未兑现机会将永久失效</el-checkbox><el-checkbox v-model="resetConfirmed" class="space-top">我确认清空业务数据，保留配置及敏感词</el-checkbox><template #footer><el-button @click="resetVisible=false">取消</el-button><el-button type="danger" :loading="mutating" @click="doReset">继续确认重置</el-button></template></el-dialog>
</template>
