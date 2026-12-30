const { chromium } = require('playwright');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM||'/usr/bin/chromium',headless:true,args:['--no-sandbox']});
 const page=await browser.newPage({viewport:{width:1440,height:1000}});
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.goto('http://127.0.0.1:8765');await page.getByRole('heading',{name:'Đăng nhập quản trị'}).waitFor();await page.screenshot({path:'docs/PANEL_LOGIN.png'});
 await page.locator('#token').fill('wrong');await page.getByRole('button',{name:'Kết nối máy chủ'}).click();await page.getByRole('alert').waitFor();
 await page.getByRole('button',{name:'Xem giao diện bằng dữ liệu mẫu'}).click();await page.getByRole('heading',{name:'Tổng quan',exact:true}).waitFor();
 await page.screenshot({path:'docs/PANEL_DASHBOARD.png'});
 await page.getByRole('button',{name:'Website',exact:true}).click();await page.getByRole('heading',{name:'Website',exact:true}).waitFor();
 await page.getByRole('textbox',{name:'Tìm website'}).fill('backup');assert.equal(await page.locator('tbody tr').count(),1);
 await page.getByRole('button',{name:'Sao lưu',exact:true}).click();assert.equal(await page.locator('tbody tr').count(),2);
 await page.getByRole('button',{name:'Dịch vụ',exact:true}).click();await page.getByRole('heading',{name:'Phiên bản phần mềm'}).waitFor();
 await page.getByRole('button',{name:'Nhật ký',exact:true}).click();await page.getByRole('heading',{name:'Nhật ký',exact:true}).first().waitFor();
 await page.getByRole('button',{name:'Lệnh quản trị',exact:true}).click();await page.getByRole('heading',{name:'Quản trị qua SSH'}).waitFor();
 await page.getByRole('button',{name:'Thoát phiên'}).click();await page.locator('#token').fill(process.env.BM_TEST_TOKEN||'0123456789012345678901234567890123456789');await page.getByRole('button',{name:'Kết nối máy chủ'}).click();await page.getByRole('heading',{name:'Tổng quan',exact:true}).waitFor();
 assert.equal(await page.getByText('Đây là chế độ trình diễn',{exact:false}).count(),0);
 await page.getByRole('button',{name:'Làm mới'}).click();
 await page.setViewportSize({width:390,height:844});await page.screenshot({path:'docs/PANEL_MOBILE.png'});
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true);
 assert.deepEqual(errors,[]);await browser.close();console.log('PASS: browser login, bad token, demo, navigation, search, real snapshot, refresh, mobile width; no JS errors');
})().catch(e=>{console.error(e);process.exit(1)})
