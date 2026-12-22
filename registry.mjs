import { Contract, ContractFactory, JsonRpcProvider, ZeroHash, keccak256 } from 'ethers'
import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { json } from 'node:stream/consumers'
import assert from 'node:assert/strict'

const chainId = Number(process.env.REGISTRY_CHAIN_ID || 31337)
const rpc = new JsonRpcProvider(process.env.REGISTRY_RPC || 'http://127.0.0.1:8545', chainId, { staticNetwork: true, cacheTimeout: -1 })
const file = process.env.REGISTRY_FILE || '.local/registry-finance.json'
const action = process.argv[2]
const names = ['NONE','APPROVED','REJECTED','FUNDED','REPAYING','CLOSED','DEFAULTED','OFFERED','ACCEPTED','DECLINED','APPROVED']

const blank=[0,0,0,0,0,0,0]
const pack=(hash,id,next,amounts=blank,agreement=ZeroHash)=>[hash,id,next,amounts,agreement]
async function deployRegistry(signer,historical=[]) {
    const { default: solc } = await import('solc')
    const content = readFileSync('contracts/LoanRegistry.sol','utf8')
    const output = JSON.parse(solc.compile(JSON.stringify({
      language:'Solidity', sources:{'LoanRegistry.sol':{content}},
      settings:{outputSelection:{'*':{'*':['abi','evm.bytecode.object']}}}
    })))
    if (!output.contracts) throw Error(JSON.stringify(output.errors))
    const { abi, evm } = output.contracts['LoanRegistry.sol'].LoanRegistry
    const registry = await new ContractFactory(abi, evm.bytecode.object, signer).deploy(historical)
    await registry.waitForDeployment()
    return registry
}

async function main() {
  assert.equal(await rpc.send('eth_chainId', []), '0x'+chainId.toString(16))
  if(chainId!==31337 && action==='workflow') throw Error('Workflow demo requires Hardhat')
  const signer = await rpc.getSigner(0)
  if (action === 'deploy') {
    if (existsSync(file)) {
      const previous = JSON.parse(readFileSync(file))
      if (await rpc.getCode(previous.address) !== '0x') {
        throw Error('Registry address already occupied. Refusing to replace it.')
      }
      if (!process.argv.includes('--new-chain')) throw Error('Chain reset. Confirm with --new-chain.')
    }
    const historic=process.argv.includes('--migration')? await json(process.stdin):[]
    const registry = await deployRegistry(signer,historic)
    const abi = JSON.parse(registry.interface.formatJson())
    const address = await registry.getAddress()
    const codeHash = keccak256(await rpc.getCode(address))
    writeFileSync(file, JSON.stringify({address, codeHash, abi}))
    return {address, codeHash}
  }
  const {address, codeHash, abi} = JSON.parse(readFileSync(file))
  assert.equal(keccak256(await rpc.getCode(address)), codeHash, 'Registry missing or changed')
  const registry = new Contract(address, abi, signer)
  if (action === 'workflow') {
    const demo = await deployRegistry(signer)
    const demoAddress = await demo.getAddress()
    assert.notEqual(await rpc.getCode(demoAddress), "0x")
    const steps = []
    let previous = ZeroHash
    const loan=[100000,1200,1,101000,0,0,0],fund=[0,0,0,0,100000,101000,100000],pay=[0,0,0,0,101000,0,101000]
    // Two monthly installments at 12% on 100000 paise.
    const emi=Number(await demo.installment(100000,1200,2))
    const outstanding=101000-emi
    const total=emi+outstanding+Math.round(outstanding/100)
    const payoff=outstanding+Math.floor((3*outstanding+50)/100)
    for (const [id,next,amounts,reason] of [
      [1,1,loan],[1,3,fund,'invalid transition'],[1,7],[1,8],
      [1,3,[...fund.slice(0,6),0],'insufficient balance'],[1,3,fund],
      [1,3,fund,'invalid transition'],[1,4,[0,0,0,0,102000,0,200000],'incorrect installment'],
      [1,4,pay],[1,5],[1,4,pay,'invalid transition'],[2,2],[2,3,fund,'invalid transition'],
      [3,1,[100000,1200,2,emi,0,0,0]],[3,7],[3,8],
      [3,3,[0,0,0,0,100000,total,100000]],[3,4,[0,0,0,0,emi,0,100000]],
      [3,5,[outstanding,0,0,0,outstanding,0,100000],'incorrect payoff'],
      [3,5,[outstanding,0,0,0,payoff,0,100000]]
    ]) {
      const blocked=Boolean(reason)
      const position = await demo.count()
      const before = Number(await demo.statusOf(id))
      const hash = keccak256(Buffer.from([demoAddress,id,position,next].join('/')))
      const args = [position,previous,[pack(hash,id,next,amounts,codeHash)]]
      const step = {loan:id, from:names[before], requested:names[next], blocked}
      if (blocked) {
        await assert.rejects(demo.append.staticCall(...args),new RegExp(reason))
        assert.equal(await demo.count(), position)
        step.reason = reason
      } else {
        const receipt = await (await demo.append(...args)).wait()
        assert.equal(receipt.status, 1)
        step.transaction = receipt.hash
        step.block = receipt.blockNumber
        previous = hash
      }
      const after = Number(await demo.statusOf(id))
      assert.equal(after, blocked ? before : next)
      steps.push({...step, state:names[after]})
    }
    assert.equal((await demo.cash(1)).lender,101000n)
    assert.equal((await demo.cash(1)).borrower,0n)
    assert.equal(await demo.remaining(1),0n)
    assert.equal(await demo.remaining(3),0n)
    assert.equal((await demo.cash(3)).lender,BigInt(emi+payoff))
    return {address:demoAddress, chainId, steps}
  }
  if (action === 'test') {
    const start = Number(await registry.count())
    const head = start ? (await registry.range(start-1,1))[0] : ZeroHash
    const entry = [pack(codeHash,0,0)]
    await registry.append.staticCall(start,head,entry)
    await assert.rejects(registry.connect(await rpc.getSigner(1)).append.staticCall(start,head,entry), /issuer only/)
    await assert.rejects(registry.append.staticCall(start+1,head,entry), /stale position/)
    await assert.rejects(registry.append.staticCall(start,head,[pack(codeHash,999999999,5)]), /invalid transition/)
    return {tests:3}
  }
  if (action === 'loan') {
    const id = process.argv[3]
    const start = Number(await registry.count())
    const head = start ? (await registry.range(start-1,1))[0] : ZeroHash
    const t=await registry.terms(id)
    async function allowed(next) {
      const due=next===3?t.principal:t.installments+1n===t.months?t.total-t.paid:t.emi
      try {
        await registry.append.staticCall(start,head,[pack(codeHash,id,next,[0,0,0,0,due,t.total,due])])
        return true
      } catch(error){if(error.code==='CALL_EXCEPTION')return false;throw error}
    }
    const events = await registry.queryFilter(registry.filters.Anchored(null,null,id), 0, 'latest')
    const receipts = events.map(e=>({block:e.blockNumber, transaction:e.transactionHash,
      status:names[Number(e.args.status)], digest:e.args.digest}))
    return {address,receipts,paid:String(t.paid),total:String(t.total),remaining:String(t.total-t.paid), status:names[Number(await registry.statusOf(id))],
      disburse:await allowed(3), repay:await allowed(4)}
  }
  const rows = await json(process.stdin)
  const count = Number(await registry.count())
  for (let i=0; i<count; i+=250) {
    const hashes = await registry.range(i, Math.min(250,count-i))
    for (const [j, hash] of hashes.entries()) {
      if (hash !== rows[i+j]?.[0]) return {address,valid:false,first_mismatch:i+j+1,anchored:count}
    }
  }
  const transactions = []
  let anchored = count
  if (action === 'sync') {
    while (anchored < rows.length) {
      const batch = rows.slice(anchored,anchored+75).map(row=>pack(...row))
      const tx = await registry.append(anchored, rows[anchored-1]?.[0] ?? ZeroHash, batch)
      await tx.wait()
      transactions.push(tx.hash)
      anchored += batch.length
    }
  }
  const pending = rows.length-anchored
  return {address,valid:pending===0,anchored,pending,transactions}
}

try { console.log(JSON.stringify(await main())) }
catch (error) { console.error(error.shortMessage ?? error.message); process.exitCode=1 }
finally { rpc.destroy() }

