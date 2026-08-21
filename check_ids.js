
const fs = require('fs');
const html = fs.readFileSync('Frontend/Project/index.html', 'utf8');
const idsInHtml = new Set([...html.matchAll(/id=[\"']([^\"']+)[\"']/g)].map(m => m[1]));
const idsInJs = new Set([...html.matchAll(/document\.getElementById\(['\"]([^'\"]+)['\"]\)/g)].map(m => m[1]));
const missing = [...idsInJs].filter(id => !idsInHtml.has(id));
console.log('Missing IDs referenced in JS:', missing);

