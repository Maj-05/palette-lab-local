const test=require('node:test')
const assert=require('node:assert/strict')
const {deflateSync}=require('node:zlib')
const {decode,chunk,signature}=require('./png')

function image(type,depth,bytes,...extra){
  const header=Buffer.from([0,0,0,3,0,0,0,1,depth,type,0,0,0])
  return new Blob([signature,chunk('IHDR',header),...extra,
    chunk('IDAT',deflateSync(Buffer.from([0,...bytes]))),chunk('IEND')])
}
const table=chunk('PLTE',[11,22,33,44,55,66,77,88,99])
const alpha=chunk('tRNS',[0,128])
test('packed indices preserve hidden RGB and implicit opacity',async()=>{
  const {p}=await decode(image(3,2,[0x1b],table,alpha))
  assert.deepEqual([...p],[11,22,33,0,44,55,66,128,77,88,99,255])
})
test('grayscale key matches before scaling',async()=>{
  const {p}=await decode(image(0,4,[0x12,0xf0],chunk('tRNS',[0,2])))
  assert.deepEqual([...p],[17,17,17,255,34,34,34,0,255,255,255,255])
})
test('invalid palette order, lengths, indices and depth',async()=>{
  for(const file of [image(3,2,[0],alpha,table),image(3,1,[0],table),
    image(3,2,[255],table),image(0,16,Array(7).fill(0)),image(0,1,[0,0])]){
    await assert.rejects(decode(file))
  }
})
test('16-bit grayscale matches full key before rounding',async()=>{
  const {p}=await decode(image(0,16,[1,1,1,2,255,255],chunk('tRNS',[1,1])))
  assert.deepEqual([...p],[1,1,1,0,1,1,1,255,255,255,255,255])
})
test('16-bit RGBA rounds alpha and validates length',async()=>{
  const bytes=[255,255,0,128,0,129,0,129]
  const {p}=await decode(image(6,16,bytes.concat(bytes,bytes)))
  assert.deepEqual([...p.slice(0,4)],[255,0,1,1])
  await assert.rejects(decode(image(6,16,bytes)))
  await assert.rejects(decode(image(3,16,[0,0,0,0,0,0],table)))
})
