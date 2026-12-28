#!/usr/bin/env node
// Usage: node build.mjs <meeting.json> [--open]   Meeting JSON se ek akeli HTML file banata hai.
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const PEOPLE = ['ritesh', 'naksha', 'khoji', 'mistri', 'jaanchu', 'saathi', 'kaptaan'];
const here = path.dirname(fileURLToPath(import.meta.url));
const file = process.argv.slice(2).find((a) => !a.startsWith('--'));
const fail = (m) => { console.error('ERROR: ' + m); process.exit(1); };
if (!file || !fs.existsSync(file)) fail('Meeting ki JSON file do.');
let m;
try { m = JSON.parse(fs.readFileSync(file, 'utf8')); } catch (e) { fail('JSON sahi nahi: ' + e.message); }

const errors = [];
const str = (v) => typeof v === 'string' && v.trim() !== '';
if (!str(m.title)) errors.push('title chahiye');
if (!Array.isArray(m.lines) || !m.lines.length) errors.push('lines khaali hai');
else m.lines.forEach((l, i) => {
  if (!PEOPLE.includes(l?.who)) errors.push(`line ${i + 1}: "${l?.who}" team mein nahi hai`);
  if (!str(l?.text)) errors.push(`line ${i + 1}: text khaali hai`);
  else if (l.text.length > 240) errors.push(`line ${i + 1}: ${l.text.length} characters, limit 240`);
});
for (const k of ['decisions', 'open']) if (m[k] !== undefined && !(Array.isArray(m[k]) && m[k].every(str))) errors.push(`${k} text ki list honi chahiye`);
if (m.actions !== undefined && !(Array.isArray(m.actions) && m.actions.every((a) => PEOPLE.includes(a?.owner) && str(a?.task)))) errors.push('har action mein sahi owner aur task chahiye');
if (errors.length) fail('\n  ' + errors.join('\n  '));

const data = JSON.stringify(m).replace(/</g, '\\u003c').replace(/\u2028/g, '\\u2028').replace(/\u2029/g, '\\u2029');
const out = file.replace(/\.json$/i, '') + '.html';
fs.writeFileSync(out, fs.readFileSync(path.join(here, 'room.html'), 'utf8').replace('"__MEETING__"', () => data));
console.log(path.resolve(out));

if (process.argv.includes('--open')) {
  const target = path.resolve(out);
  const [cmd, args] = process.platform === 'win32' ? ['explorer.exe', [target]] : process.platform === 'darwin' ? ['open', [target]] : ['xdg-open', [target]];
  spawn(cmd, args, { detached: true, stdio: 'ignore' }).on('error', () => console.log('Browser khud nahi khula. File ko double-click karo.')).unref();
}
