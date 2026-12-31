export const standardRoi = Object.freeze([.205, .40, .855, .48]);
export const labels = ['Слева', 'Сверху', 'Справа', 'Снизу'];
export const sameRoi = (a,b) => Array.isArray(a) && Array.isArray(b) && a.length === 4 && a.every((v,i)=>v===b[i]);
export const asPercentFields = roi => roi.map(v=>String(Number((v*100).toFixed(9))).replace('.', ','));

// Text inputs keep an unfinished comma intact; reject blank, exponent and units.
export function parsePercentFields(fields){
  const values=fields.map(v=>String(v).trim());
  if(values.length!==4 || values.some(v=>!/^\d{1,3}(?:[.,]\d+)?$/.test(v)))
    return {error:'Заполни все четыре поля числами от 0 до 100. Дроби можно вводить через запятую.'};
  const roi=values.map(v=>Number(v.replace(',','.'))/100);
  if(roi.some(v=>!Number.isFinite(v)||v<0||v>1))return {error:'Все границы должны находиться между 0 и 100 %.'};
  const [l,t,r,b]=roi;
  if(r<=l||b<=t)return {error:'Правая граница должна быть правее левой, нижняя ниже верхней.'};
  if(r-l<.35||b-t<.035)return {error:'Для названий наград нужна полоса шириной хотя бы 35 % и высотой 3,5 % экрана.'};
  return {roi};
}

// The stored standard tuple is a sentinel for adaptive recognition, not a crop
// guaranteed to be selected by the detector on a particular screen.
export function roiMode(saved){
  if(!Array.isArray(saved)||saved.length!==4||!saved.every(v=>Number.isFinite(v)))return 'unknown';
  return sameRoi(saved,standardRoi)?'auto':'manual';
}
