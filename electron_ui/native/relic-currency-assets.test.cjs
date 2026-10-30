'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {fileURLToPath}=require('node:url');
const {currencyIconPaths,currencyIconUrls}=require('./relic-currency-assets.cjs');

test('real Tenno Trade currency art exists in the development bundle',()=>{
  const assets=currencyIconPaths(__dirname,false);
  for(const value of Object.values(assets)){
    assert.ok(fs.existsSync(value),'Missing original UI currency artwork '+value);
    assert.ok(fs.statSync(value).size>100,'Empty icon file');
  }
  const urls=currencyIconUrls(__dirname,false);
  assert.equal(fileURLToPath(urls.platinum),assets.platinum);
  assert.equal(fileURLToPath(urls.ducats),assets.ducats);
});

test('packaged overlay points into dist, not the source public folder',()=>{
  const dev=currencyIconPaths(__dirname,false);
  const packaged=currencyIconPaths(__dirname,true);
  assert.equal(packaged.platinum,path.join(__dirname,'..','dist','wukong','ui','platinum.png'));
  assert.equal(packaged.ducats,path.join(__dirname,'..','dist','wukong','ui','ducats.png'));
  assert.notEqual(dev.platinum,packaged.platinum);
  assert.match(currencyIconUrls(__dirname,true).platinum,/^file:\/\//);
});

test('native relic alert supplies icons in the existing payload',()=>{
  const main=fs.readFileSync(path.join(__dirname,'main.cjs'),'utf8');
  assert.match(main,/currencyIcons:currencyIconUrls\(__dirname,app\.isPackaged\)/);
  assert.match(main,/win\.webContents\.send\('relic-rewards',relicOverlayState\|\|state\)/);
});
