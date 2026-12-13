const {strict: assert} = require('node:assert');
const workflow = require('../workflows/photo-review.json');
const execute = (index, data) => {
  const items = data.map(json => ({json}));
  const run = new Function('$input', workflow.nodes[index].parameters.jsCode);
  return run({all: () => items, first: () => items[0]});
};
assert.equal(workflow.active, false);
assert.throws(() => execute(2, [execute(1, [])[0].json]), /real image/);
const request = execute(2, [{sku:'A',variantId:0,imageUrl:'https://store.test/image.jpg'}])[0].json;
assert.equal(request.products[0].variantId,'0');
assert.equal(request.mode,'ecommerce');
assert.throws(() => execute(4,[{partial:true,products:[{}]}]), /complete catalog/);
const picks = execute(4, [{products:[{sku:'A',needsReview:true,backupUrls:[],reviewReasons:['blurry']}]}]);
assert.equal(picks[0].json.action,'REVIEW');
assert.equal(picks[0].json.suggestedMainUrl,'');
