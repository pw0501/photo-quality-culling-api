const assert = require('node:assert/strict');
const workflow = require('../workflows/photo-review.json');
const run = (name, rows) => {
  const code = workflow.nodes.find(n => n.name === name).parameters.jsCode;
  return new Function('$input',code)({all:()=>rows.map(json=>({json})),first:()=>({json:rows[0]})});
};
const row = {sku:'A',imageUrl:'https://shop.test/image.jpg'};
assert.throws(()=>run('Prepare batch',[{...row,imageUrl:'https://example.com/photo.jpg'}]));
assert.throws(()=>run('Prepare batch',Array(51).fill(row)));
assert.equal(run('Prepare batch',[row])[0].json.products[0].imageUrls[0],row.imageUrl);
const products = [true,false].map(needsReview=>({sku:'A',needsReview,backupUrls:[],reviewReasons:[]}));
assert.throws(()=>run('Review sheet rows',[{partial:true,products}]));
assert.deepEqual(run('Review sheet rows',[{products}]).map(r=>r.json.action),['REVIEW','CANDIDATE']);
