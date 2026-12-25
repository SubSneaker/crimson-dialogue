// A check of every component template in web\*.js without a browser (run: node static-templates.js).
//
// The page has no build step: Vue compiles each template in the browser when the part is first shown, so a mistake in a
// template shows only when someone opens that part. From web tool 0.7.0 to 0.7.4 several did: a broken quote that left
// Settings empty, a button that called pick(-1) when pick needs (list, i), a bare @click="writeLine" that handed the
// click event to a function that wants a place in the dialogue. This finds that family for every template:
//  1. the template compiles, and every expression in it is valid JavaScript;
//  2. every function a template calls gets at least as many arguments as it has parameters without a default value
//     (ALLOWED below lists the functions whose last parameters are optional on purpose, each with why);
//  3. a bare handler on a page element (@click="name") goes to a function that takes the event, or nothing;
//  4. every name a template uses is something its component gives it (setup's return, props, v-for, slot props) or
//     one of the few globals Vue lets templates use;
//  5. every component a template uses is registered (in the component or for the whole page).
'use strict';
const fs = require('fs');
const path = require('path');
const babel = require('@babel/parser');
const { parse: parseTemplate, compile } = require('@vue/compiler-dom');

const WEB = process.env.CDB_WEB || path.resolve(__dirname, '..', '..', 'web');
const FILES = fs.readdirSync(WEB).filter(f => f.endsWith('.js')).sort();

// functions whose last parameters may be left out (checked by hand: the function treats a missing one as "not given")
const ALLOWED = {
  'Conversations.openPack': 'openPack(id) opens the pack; the line to show in it is optional',
  'RotationsPage.openPack': 'openPack(id) opens the pack; the line to show in it is optional',
  'App.openPack': 'openPack(id) opens the pack (none: the Packs tab as it was); the line to show in it is optional',
  'Conversations.writeLine': 'writeLine() writes into the dialogue itself; only a branch way passes its place (path)',
  'GamePanel.convName': 'the name is only a fallback for a dialogue that is not in the list',
  'StepList.toggle': 'toggle(s, what) flips the part open or closed; toggle(s, what, on) sets it',
  'PacksPage.saveLine': 'quiet is optional (it only leaves out the "Saved." message)',
};
// what Vue lets a template use besides its component's own names (vue: isGloballyAllowed) and the template's own
const VUE_GLOBALS = new Set(('Infinity,undefined,NaN,isFinite,isNaN,parseFloat,parseInt,decodeURI,decodeURIComponent,encodeURI,' +
  'encodeURIComponent,Math,Number,Date,Array,Object,Boolean,String,RegExp,Map,Set,JSON,Intl,BigInt,console,Error,Symbol').split(','));
const TEMPLATE_NAMES = new Set(['$event', '$attrs', '$slots', '$props', '$emit', '$el', '$refs', '$data', '$options', '$nextTick', '$forceUpdate', '$watch', '$parent', '$root', 'arguments', 'true', 'false', 'null', 'this']);
const DOM_EVENTS = new Set(['click', 'mousedown', 'mouseup', 'dblclick', 'change', 'input', 'keydown', 'keyup', 'blur', 'focus', 'submit',
  'scroll', 'wheel', 'dragstart', 'dragover', 'dragleave', 'drop', 'dragend', 'pointerdown', 'pointerup', 'pointermove', 'contextmenu',
  'mouseenter', 'mouseleave', 'mousemove', 'focusin', 'focusout', 'paste', 'load', 'error', 'ended', 'toggle']);
const EVENT_PARAMS = new Set(['e', 'ev', 'evt', 'event', '$event']);

function walk(node, fn, parent) {
  if (!node || typeof node.type !== 'string') return;
  if (fn(node, parent) === false) return;
  for (const k of Object.keys(node)) {
    if (k === 'loc' || k === 'start' || k === 'end' || k === 'extra' || k === 'leadingComments' || k === 'trailingComments') continue;
    const v = node[k];
    if (Array.isArray(v)) v.forEach(x => x && typeof x.type === 'string' && walk(x, fn, node));
    else if (v && typeof v.type === 'string') walk(v, fn, node);
  }
}
function paramInfo(fnNode) {
  const ps = fnNode.params || [];
  let required = 0;
  for (const p of ps) { if (p.type === 'AssignmentPattern' || p.type === 'RestElement') break; required++; }
  const first = ps[0] ? (ps[0].type === 'Identifier' ? ps[0].name : ps[0].type === 'AssignmentPattern' && ps[0].left.type === 'Identifier' ? ps[0].left.name : '{…}') : '';
  return { required, total: ps.length, first, names: ps.map(p => p.type === 'Identifier' ? p.name : p.type === 'AssignmentPattern' && p.left.type === 'Identifier' ? p.left.name : '…') };
}
const isFn = (n) => n && ['FunctionExpression', 'ArrowFunctionExpression', 'FunctionDeclaration', 'ObjectMethod'].includes(n.type);

// ------------------------------------------------------------------ the page's scripts
const globalsFns = new Map();     // top-level functions of every file: name -> param info
const globalNames = new Set();    // every top-level name (functions, consts, lets)
const globalComponents = new Set();
const CTX = new Map();            // the dialogue editor's ctx (see below): name -> param info
const components = [];            // {file, line, name, template, scope: Map(name -> info|null), open, comps: Set}
for (const file of FILES) {
  const src = fs.readFileSync(path.join(WEB, file), 'utf-8');
  const ast = babel.parse(src, { sourceType: 'script', errorRecovery: false });
  for (const st of ast.program.body) {
    if (st.type === 'FunctionDeclaration' && st.id) { globalsFns.set(st.id.name, paramInfo(st)); globalNames.add(st.id.name); }
    if (st.type === 'VariableDeclaration') for (const d of st.declarations) {
      if (d.id.type === 'Identifier') { globalNames.add(d.id.name); if (isFn(d.init)) globalsFns.set(d.id.name, paramInfo(d.init)); }
      if (d.id.type === 'ObjectPattern') for (const pr of d.id.properties) if (pr.value && pr.value.type === 'Identifier') globalNames.add(pr.value.name);
    }
  }
  walk(ast, (n) => {
    // app.component('Name', X) and for (const [name, c] of Object.entries({ A, B })) app.component(name, c)
    if (n.type === 'CallExpression' && n.callee.type === 'MemberExpression' && n.callee.property.name === 'component' && n.arguments[0]?.type === 'StringLiteral') globalComponents.add(n.arguments[0].value);
    if (n.type === 'ForOfStatement' && n.right.type === 'CallExpression' && n.right.callee.property?.name === 'entries' && n.right.arguments[0]?.type === 'ObjectExpression'
      && JSON.stringify(src.slice(n.body.start, n.body.end)).includes('app.component')) for (const pr of n.right.arguments[0].properties) globalComponents.add(pr.key.name);
    if (n.type !== 'ObjectExpression') return;
    const tp = n.properties.find(p => p.key && (p.key.name === 'template') && p.value);
    if (!tp) return;
    if (tp.value.type !== 'TemplateLiteral' && tp.value.type !== 'StringLiteral') { components.push({ file, line: tp.loc.start.line, name: `${file}:${tp.loc.start.line}`, broken: 'the template is not written out as one string, so it cannot be checked' }); return; }
    if (tp.value.type === 'TemplateLiteral' && tp.value.expressions.length) { components.push({ file, line: tp.loc.start.line, name: `${file}:${tp.loc.start.line}`, broken: 'the template has ${…} in it' }); return; }
    const text = tp.value.type === 'StringLiteral' ? tp.value.value : tp.value.quasis[0].value.cooked;
    const c = { file, line: n.loc.start.line, template: text, scope: new Map(), open: false, comps: new Set(), name: '' };
    const holder = null;
    // the component's name: const Name = { ... }
    c.name = (src.slice(Math.max(0, n.start - 80), n.start).match(/(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*$/) || [])[1] || `${file}:${c.line}`;
    for (const p of n.properties) {
      const key = p.key && (p.key.name || p.key.value);
      if (key === 'components' && p.value.type === 'ObjectExpression') for (const x of p.value.properties) c.comps.add(x.key.name || x.key.value);
      if (key === 'props') {
        if (p.value.type === 'ObjectExpression') for (const x of p.value.properties) c.scope.set(x.key.name || x.key.value, null);
        if (p.value.type === 'ArrayExpression') for (const x of p.value.elements) c.scope.set(x.value, null);
      }
      if (key === 'emits' || key === 'name' || key === 'template') continue;
      if (key === 'setup' && (isFn(p) || isFn(p.value))) {
        const fnNode = isFn(p) ? p : p.value;
        const local = new Map();
        // every function and const defined anywhere in setup (closures included): name -> info
        walk(fnNode.body, (m) => {
          if (m.type === 'FunctionDeclaration' && m.id) local.set(m.id.name, paramInfo(m));
          if (m.type === 'VariableDeclarator' && m.id.type === 'Identifier') local.set(m.id.name, isFn(m.init) ? paramInfo(m.init) : null);
        });
        // the object the dialogue editor hands to the branch editor's parts (`ctx`, branches.js StepList): its functions,
        // so a template's ctx.pick(steps, i) is checked like a call of the editor's own pick(list, i)
        walk(fnNode.body, (m) => {
          if (m.type !== 'VariableDeclarator' || m.id.name !== 'ctx' || m.init?.type !== 'CallExpression' || m.init.arguments[0]?.type !== 'ObjectExpression') return;
          for (const pr of m.init.arguments[0].properties) {
            if (pr.type === 'SpreadElement' || pr.kind === 'get') continue;
            const name = pr.key.name || pr.key.value;
            if (pr.type === 'ObjectMethod') CTX.set(name, paramInfo(pr));
            else if (isFn(pr.value)) CTX.set(name, paramInfo(pr.value));
            else if (pr.value.type === 'Identifier') CTX.set(name, local.get(pr.value.name) || globalsFns.get(pr.value.name) || null);
          }
        });
        const ret = fnNode.body.body.filter(s => s.type === 'ReturnStatement').pop();
        if (!ret || !ret.argument) { c.open = true; continue; }
        const obj = ret.argument.type === 'ObjectExpression' ? ret.argument : null;
        if (!obj) { c.open = true; continue; }
        for (const pr of obj.properties) {
          if (pr.type === 'SpreadElement') { c.open = true; continue; }
          const name = pr.key.name || pr.key.value;
          if (pr.type === 'ObjectMethod') { c.scope.set(name, paramInfo(pr)); continue; }
          const v = pr.value;
          if (isFn(v)) c.scope.set(name, paramInfo(v));
          else if (v.type === 'Identifier') c.scope.set(name, local.has(v.name) ? local.get(v.name) : (globalsFns.get(v.name) || null));
          else c.scope.set(name, null);
        }
      }
    }
    components.push(c);
  });
}

// ------------------------------------------------------------------ each template
const problems = [];
const say = (c, msg) => problems.push(`${c.file}:${c.line} ${c.name}: ${msg}`);
function parseExpr(code, statements) {
  if (statements) return babel.parse(code, { sourceType: 'script', allowReturnOutsideFunction: true }).program;
  return babel.parseExpression(code);
}
// free names used by an expression (not object keys, not member names, not the expression's own arrow parameters)
function freeNames(ast) {
  const out = [];
  const visit = (node, locals, parent, key) => {
    if (!node || typeof node.type !== 'string') return;
    if (node.type === 'Identifier') {
      if (parent && ((parent.type === 'MemberExpression' || parent.type === 'OptionalMemberExpression') && key === 'property' && !parent.computed)) return;
      if (parent && (parent.type === 'ObjectProperty') && key === 'key' && !parent.computed) return;
      if (!locals.has(node.name)) out.push(node);
      return;
    }
    let inner = locals;
    if (node.type === 'ArrowFunctionExpression' || node.type === 'FunctionExpression') {
      inner = new Set(locals);
      for (const p of node.params) walk(p, (m) => { if (m.type === 'Identifier') inner.add(m.name); });
      visit(node.body, inner, node, 'body');
      return;
    }
    if (node.type === 'VariableDeclarator') { walk(node.id, (m) => { if (m.type === 'Identifier') locals.add(m.name); }); visit(node.init, locals, node, 'init'); return; }
    for (const k of Object.keys(node)) {
      if (['loc', 'start', 'end', 'extra', 'type'].includes(k)) continue;
      const v = node[k];
      if (Array.isArray(v)) v.forEach(x => visit(x, inner, node, k));
      else if (v && typeof v.type === 'string') visit(v, inner, node, k);
    }
  };
  visit(ast, new Set(), null, '');
  return out;
}
function calls(ast) {
  const out = [];
  walk(ast, (n) => { if ((n.type === 'CallExpression' || n.type === 'OptionalCallExpression') && n.callee.type === 'Identifier') out.push(n); });
  return out;
}
const known = (c, name, locals) => locals.has(name) || c.scope.has(name) || VUE_GLOBALS.has(name) || TEMPLATE_NAMES.has(name);
const infoOf = (c, name) => (c.scope.has(name) ? c.scope.get(name) : null);
const isComponentTag = (tag) => /^[A-Z]/.test(tag) || (tag.includes('-') && !['font-face'].includes(tag));
const pascal = (tag) => tag.includes('-') ? tag.split('-').map(s => s[0].toUpperCase() + s.slice(1)).join('') : tag;

for (const c of components) {
  if (c.broken) { say(c, c.broken); continue; }
  // 1. it compiles (in Node the compiler checks every expression with Babel when identifiers are prefixed)
  try { compile(c.template, { prefixIdentifiers: true, hoistStatic: false, onError: (e) => say(c, 'does not compile: ' + e.message + (e.loc ? ` (template line ${e.loc.start.line}: ${c.template.split('\n')[e.loc.start.line - 1].trim().slice(0, 140)})` : '')) }); }
  catch (e) { say(c, 'does not compile: ' + e.message); continue; }
  let root;
  try { root = parseTemplate(c.template); } catch (e) { say(c, 'cannot be read: ' + e.message); continue; }
  const check = (code, locals, where, statements, onNative) => {
    let ast;
    try { ast = parseExpr(code, statements); } catch (e) { say(c, `${where}: “${code.slice(0, 120)}” is not valid JavaScript (${e.message})`); return; }
    if (!c.open) for (const id of freeNames(ast)) if (!known(c, id.name, locals) && !globalNames.has(id.name)) say(c, `${where}: “${id.name}” is not given to this template (not in setup's return, props, v-for or slot props)`);
    else if (!c.open) { /* a page-wide name the component does not hand over: Vue cannot see it */ }
    if (!c.open) for (const id of freeNames(ast)) if (!known(c, id.name, locals) && globalNames.has(id.name)) say(c, `${where}: “${id.name}” is a name of the page's scripts, but this component does not hand it to its template, so Vue sees undefined`);
    for (const call of calls(ast)) {
      const name = call.callee.name;
      if (locals.has(name)) continue;
      const info = infoOf(c, name);
      if (!info) continue;
      const n = call.arguments.length;
      if (call.arguments.some(a => a.type === 'SpreadElement')) continue;
      if (n < info.required && !ALLOWED[`${c.name}.${name}`]) say(c, `${where}: ${name}(${code.slice(call.start, call.end).slice(name.length + 1, -1)}) passes ${n} argument${n === 1 ? '' : 's'}, but ${name}(${info.names.join(', ')}) needs ${info.required}`);
    }
    // ctx.fn(…) in a template that is handed the editor's ctx
    if (c.scope.has('ctx')) walk(ast, (call) => {
      if (call.type !== 'CallExpression' || call.callee.type !== 'MemberExpression' || call.callee.computed || call.callee.object.type !== 'Identifier' || call.callee.object.name !== 'ctx') return;
      const name = call.callee.property.name;
      if (!CTX.has(name)) { say(c, `${where}: ctx.${name}(…) is not something the dialogue editor hands over in ctx`); return; }
      const info = CTX.get(name);
      if (!info || call.arguments.some(a => a.type === 'SpreadElement')) return;
      const n = call.arguments.length;
      if (n < info.required && !ALLOWED['ctx.' + name]) say(c, `${where}: ctx.${name}(…) passes ${n} argument${n === 1 ? '' : 's'}, but ${name}(${info.names.join(', ')}) needs ${info.required}`);
    });
  };
  const visit = (node, locals) => {
    if (node.type === 5) { check(node.content.content, locals, `{{ ${node.content.content.trim().slice(0, 60)} }}`); return; }   // interpolation
    if (node.type !== 1 && node.type !== 0) { (node.children || []).forEach(ch => visit(ch, locals)); return; }
    let inner = locals;
    const tag = node.tag || '';
    if (node.type === 1 && isComponentTag(tag) && !['Transition', 'KeepAlive', 'Teleport', 'TransitionGroup', 'Suspense', 'component', 'template', 'slot'].includes(tag)) {
      const name = pascal(tag);
      if (!c.comps.has(name) && !globalComponents.has(name)) say(c, `<${tag}> is not a registered component here`);
    }
    for (const p of node.props || []) {
      if (p.type !== 7) continue;                       // a directive
      if (p.name === 'for' && p.exp) {
        const m = /^\s*(\([^)]*\)|\[[^\]]*\]|\{[^}]*\}|[\w$]+)\s+(?:in|of)\s+([\s\S]+)$/.exec(p.exp.content);
        if (m) {
          check(m[2], locals, `v-for="${p.exp.content.trim().slice(0, 60)}"`);
          inner = new Set(locals);
          const lhs = m[1].startsWith('(') ? m[1] : '(' + m[1] + ')';
          for (const prm of parseExpr(lhs + ' => 0').params) walk(prm, (x) => { if (x.type === 'Identifier') inner.add(x.name); });
        } else say(c, `v-for="${p.exp.content}" cannot be read`);
      }
      if (p.name === 'slot' && p.exp) { inner = new Set(locals); walk(parseExpr('(' + p.exp.content + ') => 0').params[0] || {}, (m) => { if (m.type === 'Identifier') inner.add(m.name); }); }
    }
    for (const p of node.props || []) {
      if (p.type !== 7 || !p.exp || p.name === 'for' || p.name === 'slot') continue;
      const code = p.exp.content, arg = p.arg && p.arg.content;
      if (p.name === 'on') {
        const simple = /^[A-Za-z_$][\w$]*(\.[A-Za-z_$][\w$]*)*$/.test(code.trim());
        if (simple) {
          check(code, inner, `@${arg}="${code}"`);
          const name = code.trim();
          const native = node.type === 1 && !isComponentTag(tag);
          const info = !name.includes('.') && infoOf(c, name);
          if (native && DOM_EVENTS.has(arg) && info && info.first && !EVENT_PARAMS.has(info.first))
            say(c, `@${arg}="${name}" hands the ${arg} event to ${name}(${info.names.join(', ')}), whose first parameter is not the event: write @${arg}="${name}()" or pass what it needs`);
        } else {
          const fnLike = /^\s*(\([^)]*\)|[\w$]+)\s*=>/.test(code) || /^\s*function[\s(]/.test(code);
          check(code, new Set([...inner, '$event']), `@${arg}="${code.trim().slice(0, 60)}"`, !fnLike);
        }
        continue;
      }
      check(code, inner, `${p.name === 'bind' ? ':' + (arg || '') : 'v-' + p.name}="${code.trim().slice(0, 60)}"`);
    }
    (node.children || []).forEach(ch => visit(ch, inner));
  };
  visit(root, new Set());
}

// every "template:" written in the files must have been found and checked above (nothing skipped by accident)
const written = FILES.reduce((n, f) => n + (fs.readFileSync(path.join(WEB, f), 'utf-8').match(/(^|[^\w$])template\s*:/g) || []).length, 0);
if (written !== components.length) problems.push(written + ' templates are written in web\\*.js but ' + components.length + ' were found and checked');

module.exports = { problems, components, written };
if (require.main === module) {
  console.log(`${components.length} templates in ${FILES.length} files checked (${written} written).`);
  if (problems.length) { console.log(problems.join('\n')); process.exitCode = 1; }
  else console.log('No problems found.');
}
