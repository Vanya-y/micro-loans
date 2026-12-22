import { unixfs } from '@helia/unixfs'
import { FsBlockstore } from 'blockstore-fs'
import { CID } from 'multiformats/cid'
import { buffer } from 'node:stream/consumers'
import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import {once} from 'node:events'

async function node(folder, fn){
 const blocks = new FsBlockstore(folder)
 await blocks.open()
 try {return await fn(unixfs({blockstore:blocks}))}
 finally {await blocks.close()}
}
const cid=process.argv[2]
const mirror=process.env.IPFS_MIRROR || '.local/replica'
async function peer(bytes){
 const child=spawn(process.execPath,[fileURLToPath(import.meta.url),'','store-replica'],{windowsHide:true})
 const done=once(child,'close')
 child.stdin.end(bytes)
 const reply=await buffer(child.stdout)
 const [status]=await done
 if(status)throw Error('Replica unavailable')
 return reply.toString().trim()
}
if(process.argv[3]==='store-replica'){
 const bytes=await buffer(process.stdin)
 console.log(await node(mirror,async fs=>(await fs.addBytes(bytes)).toString()))
}else if(cid){
 await node(process.argv[3]==='mirror'?mirror:'.local/blocks',async fs=>{
    for await(const part of fs.cat(CID.parse(cid)))process.stdout.write(part)
 })
}else{
 const bytes=await buffer(process.stdin)
 const refs=await Promise.all([node('.local/blocks',async fs=>(await fs.addBytes(bytes)).toString()),peer(bytes)])
 assert.equal(refs[0],refs[1])
 console.log(refs[0])
}
