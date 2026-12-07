import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
export default defineConfig({plugins:[vue(),{
  name:'inline-user-css', enforce:'post',
  generateBundle(_,bundle){
    const html=bundle['index.html']
    if(html?.type!=='asset'||typeof html.source!=='string')return
    html.source=html.source.replace(/<link\b[^>]*href="([^"]+\.css)"[^>]*>/g,(tag,path:string)=>{
      const css=bundle[path.replace(/^\//,'')]
      return css?.type==='asset'&&typeof css.source==='string'?`<style>${css.source}</style>`:tag
    })
  }
}],server:{port:5173,proxy:{'/api':'http://127.0.0.1:8000'}},build:{sourcemap:false}})
