'use strict';
const path=require('node:path');
const {pathToFileURL}=require('node:url');

// Reuse the exact currency PNGs rendered by App.svelte. The overlay is a
// separate file:// renderer, so its icon base differs in dev and packaged builds.
function currencyIconPaths(nativeDir,packaged){
  const root=path.resolve(nativeDir,'..',packaged?'dist':'public','wukong','ui');
  return {platinum:path.join(root,'platinum.png'),ducats:path.join(root,'ducats.png')};
}
function currencyIconUrls(nativeDir,packaged){
  const paths=currencyIconPaths(nativeDir,packaged);
  return {platinum:pathToFileURL(paths.platinum).href,
          ducats:pathToFileURL(paths.ducats).href};
}
module.exports={currencyIconPaths,currencyIconUrls};
