/* Verify the preparation file as a local, network-free document and its fallback. */
const {pathToFileURL}=require('node:url')
const {readFileSync}=require('node:fs')
const assert=require('node:assert/strict')
module.exports=async function(browser,path,trip) {
  const text=readFileSync(path,'utf8')
  const begin='<script>window.prepData='
  const start=text.indexOf(begin)
  const end=text.indexOf(';\nwindow.travelSchema=',start+begin.length)
  assert.ok(start>=0 && end>start)
  const data=JSON.parse(text.slice(start+begin.length,end))
  assert.equal(data.trip_id,trip.trip_id)
  assert.equal(data.revision,trip.revision)
  const events=data.events.length
  const pages=[[path,true],[path,false],[path.replace(/prepare\.html$/,'prepare_offline.html'),false]]
  for (const [file,js] of pages) {
    const page=await browser.newPage({offline:true,javaScriptEnabled:js,viewport:{width:320,height:770}})
    const errors=[]
    page.on('pageerror',err=>errors.push(err.name))
    page.on('request',r=>{if(/^https?:/.test(r.url()))errors.push('external request')})
    await page.goto(pathToFileURL(file).href)
    if (js) {
      await page.locator('#stats').waitFor({timeout:3000})
      const tabs=await page.locator('.rail button').all()
      assert.ok(tabs.length>=2)
      for(const tab of tabs){
        await tab.click({timeout:3500})
        assert.equal(await tab.getAttribute('aria-pressed'),'true')
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false,
          '行前准备手机溢出 '+await tab.textContent())
      }
      await page.locator('#feedback').fill('本机隔离测试')
      await page.reload()
      assert.equal(await page.locator('#feedback').inputValue(),'本机隔离测试')
      const start=Date.now()
      const [download]=await Promise.all([page.waitForEvent('download',{timeout:15000}),
        page.locator('[data-action=handoff]').click({timeout:5000})]).catch(e=>{
          throw Error('等待行前反馈下载失败，耗时 '+(Date.now()-start)+' ms',{cause:e})
        })
      const payload=JSON.parse(readFileSync(await download.path(),'utf8'))
      assert.equal(payload.trip_id,trip.trip_id)
      assert.equal(payload.feedback,'本机隔离测试')
      assert.ok(!('ledger' in payload))
    }else{
      assert.equal(await page.locator('.prep-flat article[data-event]:visible').count(),events)
      assert.equal(await page.locator('.prep-flat article[data-prep]:visible').count(),data.groups.length)
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false)
      if(file!==path)assert.equal(await page.locator('script,a,input,details,button,iframe').count(),0)
    }
    assert.deepEqual(errors,[])
    await page.close()
  }
}
