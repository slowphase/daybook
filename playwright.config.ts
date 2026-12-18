import {defineConfig} from '@playwright/test'
const runner=process.env.APP_ENV
const live=process.env.DAYBOOK_BRIDGE!=='1'
if(live && !['dev','qa'].includes(runner??'')) throw Error('Select an isolated runner')
const baseURL=live?(runner==='dev'?'https://127.0.0.1:19441':'https://127.0.0.2:19442'):'https://daybook.invalid'
export default defineConfig({
  workers:1, timeout:30000, testDir:'tests/browser',reporter:'list',retries:0,
  use:{baseURL,serviceWorkers:live?"allow":"block",ignoreHTTPSErrors:false,trace:'off',video:'off',screenshot:'off'},
  projects:(['chromium','webkit','firefox'] as const).map(browserName=>({name:browserName,use:{browserName,...(browserName==='chromium'?{channel:'chromium',launchOptions:{args:['--disable-gpu']}}:{})}}))
})
