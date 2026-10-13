'use strict';
/**
 * WFM is a client-rendered site and direct deep links can fail in an embedded
 * Chromium session. Keep the auth window open and fall back to the public home
 * page so the user can navigate to Sign In using the site's own menu.
 * Never downgrade HTTPS, change browser identity, or bypass WFM protections.
 */
const SIGNIN_URL='https://warframe.market/auth/signin';
const HOME_URL='https://warframe.market/';

async function loadMarketLoginPage(contents){
  try {
    await contents.loadURL(SIGNIN_URL);
    return {loaded:true,kind:'signin'};
  } catch (primary) {
    if(contents.isDestroyed?.()) return {loaded:false,kind:'closed'};
    try {
      await contents.loadURL(HOME_URL);
      return {loaded:true,kind:'home-fallback'};
    } catch (fallback) {
      if(contents.isDestroyed?.()) return {loaded:false,kind:'closed'};
      return {loaded:false,kind:'network-error',code:Number.isInteger(fallback?.errno)?fallback.errno:null};
    }
  }
}
module.exports={SIGNIN_URL,HOME_URL,loadMarketLoginPage};
