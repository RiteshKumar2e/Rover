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

// Google Cloud Text-to-Speech (Chirp 3 HD): har agent ki alag, insaan jaisi awaaz. Key sirf env se aati hai aur
// HTML mein nahi jaati. Key na ho ya Google fail ho toh page browser ki awaaz use karta hai.
const VOICES = { ritesh: 'Puck', naksha: 'Charon', khoji: 'Aoede', mistri: 'Fenrir', jaanchu: 'Kore', saathi: 'Leda', kaptaan: 'Orus' };
const key = process.env.GOOGLE_TTS_API_KEY;
m.lines.forEach((l) => { delete l.audio; });
if (key) {
  const say = async (l) => {
    const r = await fetch('https://texttospeech.googleapis.com/v1/text:synthesize', {
      method: 'POST', signal: AbortSignal.timeout(30000),
      headers: { 'Content-Type': 'application/json', 'X-Goog-Api-Key': key },
      body: JSON.stringify({ input: { text: l.text }, voice: { languageCode: 'hi-IN', name: `hi-IN-Chirp3-HD-${VOICES[l.who]}` }, audioConfig: { audioEncoding: 'MP3' } }),
    });
    const j = await r.json().catch(() => ({}));
    if (!r.ok || !j.audioContent) throw new Error(`${r.status} ${j.error?.message || 'audio nahi mila'}`);
    return j.audioContent;
  };
  try {
    const clips = [];
    for (let i = 0; i < m.lines.length; i += 5) clips.push(...await Promise.all(m.lines.slice(i, i + 5).map(say)));
    clips.forEach((c, i) => { m.lines[i].audio = c; });
    console.log(`Google awaaz: ${clips.length} lines`);
  } catch (e) { console.log('Google awaaz nahi bani, browser ki awaaz chalegi: ' + e.message.replaceAll(key, '***')); }
} else console.log('GOOGLE_TTS_API_KEY nahi mili, browser ki awaaz chalegi.');

const data = JSON.stringify(m).replace(/</g, '\\u003c').replace(/\u2028/g, '\\u2028').replace(/\u2029/g, '\\u2029');
const out = file.replace(/\.json$/i, '') + '.html';
fs.writeFileSync(out, fs.readFileSync(path.join(here, 'room.html'), 'utf8').replace('"__MEETING__"', () => data));
console.log(path.resolve(out));

if (process.argv.includes('--open')) {
  const target = path.resolve(out);
  const [cmd, args] = process.platform === 'win32' ? ['explorer.exe', [target]] : process.platform === 'darwin' ? ['open', [target]] : ['xdg-open', [target]];
  spawn(cmd, args, { detached: true, stdio: 'ignore' }).on('error', () => console.log('Browser khud nahi khula. File ko double-click karo.')).unref();
}
