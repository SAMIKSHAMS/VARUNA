
// Lists element ids used via document.getElementById() that do not exist in the page.
// Usage: node Frontend/tools/check_dom_ids.js
const fs = require('fs');
const path = require('path');
const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const idsInHtml = new Set([...html.matchAll(/id=[\"']([^\"']+)[\"']/g)].map(m => m[1]));
const idsInJs = new Set([...html.matchAll(/document\.getElementById\(['\"]([^'\"]+)['\"]\)/g)].map(m => m[1]));
const missing = [...idsInJs].filter(id => !idsInHtml.has(id));
console.log('Missing IDs referenced in JS:', missing);

