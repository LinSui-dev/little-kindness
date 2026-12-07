export const STORAGE_KEY='blessing-box.current.v1'

export interface Submission {
  activityId:string
  requestId:string
  content:string
  anonymous:boolean
  author:string
}

export interface SavedParticipation {
  activityId:string
  requestId:string
  token:string
  status:string
  createdAt:string
  body?:Submission
  participationId?:string
}

export class ChangedParticipation extends Error {
  constructor(){super('参与记录已在另一个页面更新，正在为你恢复。')}
}

export function readSaved():SavedParticipation|undefined {
  let raw:string|null
  try{raw=localStorage.getItem(STORAGE_KEY)}
  catch{throw new Error('浏览器无法读取参与凭证，请允许网站存储后重试。')}
  if(!raw)return
  let value:SavedParticipation
  try{value=JSON.parse(raw)}catch{throw new Error('本地参与记录无法读取，请保留页面并联系现场工作人员。')}
  if(!value || typeof value!=='object' ||
    !['activityId','requestId','token','status','createdAt'].every(key=>typeof value[key as keyof SavedParticipation]==='string') ||
    !/^[A-Za-z0-9_-]{22,128}$/.test(value.token)){
    throw new Error('本地参与记录不完整，请保留页面并联系现场工作人员。')
  }
  if(value.body && (typeof value.body!=='object' ||
    value.body.activityId!==value.activityId || value.body.requestId!==value.requestId ||
    typeof value.body.content!=='string' || typeof value.body.anonymous!=='boolean' || typeof value.body.author!=='string')){
    throw new Error('上次提交的草稿不完整，请保留页面并联系现场工作人员。')
  }
  return value
}

export function writeSaved(value:SavedParticipation){
  const old=readSaved()
  if(old && old.requestId!==value.requestId)throw new ChangedParticipation()
  try{localStorage.setItem(STORAGE_KEY,JSON.stringify(value))}
  catch{throw new Error('浏览器无法保存参与凭证，请允许网站存储后再参与。')}
}

export function removeSaved(expectedRequestId?:string){
  const old=readSaved()
  if(old && old.requestId!==expectedRequestId)throw new ChangedParticipation()
  try{localStorage.removeItem(STORAGE_KEY)}
  catch{throw new Error('浏览器无法更新参与记录，请检查网站存储设置。')}
}

export async function withParticipationLock(action:()=>Promise<void>){
  if(navigator.locks){
    await navigator.locks.request('blessing-box.current', {mode:'exclusive',ifAvailable:true},async lock=>{
      if(!lock)throw new Error('另一个页面正在处理你的祝福，请稍候再试。')
      await action()
    })
  }else{
    // Older browsers still compare the saved request identity before every change.
    await action()
  }
}
