let csrf=''
let sessionPending:Promise<void>|undefined
export async function request(path:string,method='GET',body?:unknown):Promise<Response>{
  if(!csrf && method!=='GET') await session()
  const form=body instanceof FormData
  const controller=new AbortController(),timeout=window.setTimeout(()=>controller.abort(),60000)
  let response:Response
  try{response=await fetch('/api/v1/admin'+path,{
    method,cache:'no-store',credentials:'same-origin',
    signal:controller.signal,
    headers:{...(!form && body?{'Content-Type':'application/json'}:{}),...(method!=='GET'?{'X-CSRF-Token':csrf}:{})},
    ...(body?{body:form?body as FormData:JSON.stringify(body)}:{})
  })}catch{
    throw new Error(method==='GET'?'无法连接管理服务，请检查服务状态后重试。':'网络中断或请求超时，请先刷新核对操作结果，避免重复写入。')
  }finally{clearTimeout(timeout)}
  if(!response.ok){
    const result=await response.json().catch(()=>null)
    if(response.status===403)csrf=''
    throw new Error(result?.message||'服务暂不可用，请稍后重试。')
  }
  return response
}
export async function api<T=any>(path:string,method='GET',body?:unknown):Promise<T>{
  return (await (await request(path,method,body)).json()).data
}
export async function session(){
  if(!sessionPending)sessionPending=api<{csrfToken:string}>('/session').then(data=>{csrf=data.csrfToken}).finally(()=>{sessionPending=undefined})
  await sessionPending
}
export async function download(path:string,filename:string,method='GET'){
  const response=await request(path,method),blob=await response.blob(),url=URL.createObjectURL(blob)
  const link=document.createElement('a');link.href=url;link.download=filename;link.click();setTimeout(()=>URL.revokeObjectURL(url),10000)
}
