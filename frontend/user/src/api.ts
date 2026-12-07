export class ApiError extends Error {
  constructor(public code:string, message:string, public status:number){super(message)}
}
export async function api<T>(path:string, method='GET', body?:unknown, token?:string):Promise<T>{
  const controller=new AbortController()
  const timer=window.setTimeout(()=>controller.abort(),15000)
  try {
    const response=await fetch('/api/v1/public'+path,{
      method, cache:'no-store',signal:controller.signal,
      headers:{...(body?{'Content-Type':'application/json'}:{}),...(token?{Authorization:'Bearer '+token}:{}),...(/\.ngrok-free\.(app|dev)$/.test(location.hostname)?{'ngrok-skip-browser-warning':'1'}:{})},
      ...(body?{body:JSON.stringify(body)}:{})
    })
    const data=await response.json().catch(()=>null)
    if(!response.ok || !data || data.code!=='OK') throw new ApiError(data?.code||'NETWORK_ERROR',data?.message||'网络有些忙，请稍后重试。',response.status)
    return data.data
  } catch(error){
    if(error instanceof ApiError) throw error
    throw new ApiError('NETWORK_ERROR','暂时没有连上网络，你的参与记录会为你保留。',0)
  } finally {clearTimeout(timer)}
}
