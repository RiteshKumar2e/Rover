#!/usr/bin/env node
// Ritesh AI team guard: PreToolUse hook. Koi dependency nahi.
// deny = ruk jao, ask = Ritesh se poochho, kuch nahi = normal permission flow.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const SECRET = /\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}|\bAKIA[0-9A-Z]{16}\b|\bgh[pousr]_[A-Za-z0-9]{30,}|\bgithub_pat_\w{40,}|\bAIza[\w-]{35}|\bxox[abpr]-[\w-]{20,}|-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----|\beyJ[\w-]{15,}\.[\w-]{20,}\.[\w-]{20,}/;
// sqlite+libsql:// Turso ka SQLAlchemy driver hai, isliye allowed.
const LOCAL_DB = /\bbetter-sqlite3\b|\baiosqlite\b|\bimport\s+sqlite3\b|\bfrom\s+sqlite3\b|(?:require\(|from\s+)['"](?:node:sqlite|sqlite3?|bun:sqlite)['"]|\bsqlite(?!\+libsql)(?:\+\w+)?:\/\/|['"`=]file:[^'"`\s]*\.(?:db|sqlite3?)\b|:memory:/i;
const DB_INSTALL = /\b(?:npm|pnpm|yarn|bun|pip3?|uv|poetry)\b[^;&|]*\b(?:install|i|add)\b[^;&|]*\b(?:better-sqlite3|sqlite3|aiosqlite)\b/i;
const ENV_NAME = /^\.env(?:\.(?!example$|sample$|template$).+)?$/i;
const ENV_CMD = /\b(?:cat|less|more|head|tail|bat|type|grep|rg|sed|awk|cp|mv|strings|base64|xxd|Get-Content|gc|git\s+add)\b[^;&|\n]*(?:^|[\s\/\\"'])\.env(?!\.(?:example|sample|template)\b)(?:\.\w+)?(?=$|[\s"';&|)])/im;
const RISKY = [
  [/\bgit\b[^;&|\n]*\bpush\b/i, 'git push'],
  [/\bgit\b[^;&|\n]*\b(?:reset\s+--hard|clean\s+-\w*f|branch\s+-D)\b/i, 'git history ya files mitana'],
  [/\brm\s+(?:-\w+\s+)*-\w*[rf]|\brm\s+--(?:recursive|force)|\bRemove-Item\b[^;|\n]*-(?:Recurse|Force)|\brmdir\s+\/s/i, 'files delete karna'],
  [/\b(?:vercel|netlify|railway|flyctl|fly|wrangler|render|firebase|gcloud|heroku)\b[^;&|\n]*(?:\b(?:deploy|up|publish)\b|\s--prod\b)|\bvercel\s*(?:$|[;&|])/i, 'deploy'],
  [/\b(?:npm|pnpm|yarn)\s+publish\b|\btwine\s+upload\b|\bgh\s+(?:release\s+create|pr\s+merge|repo\s+delete)\b/i, 'publish ya merge'],
  [/\b(?:drop\s+(?:table|database)|truncate\s+table)\b|\bturso\s+db\s+destroy\b/i, 'database delete'],
];
const QA_MUTATE = /\bgit\b[^;&|\n]*\b(?:commit|add|checkout|restore|stash|merge|rebase|apply|reset|clean)\b|\bsed\b[^;&|\n]*\s-\w*i|\bperl\b[^;&|\n]*\s-\w*i|(?:^|[;&|]\s*)(?:rm|mv|tee|truncate)\s|--fix\b|\bprettier\b[^;&|\n]*(?:--write|\s-w\b)/i;

const norm = (p) => p.split(path.sep).join('/').replace(/\\/g, '/');
function inside(root, file, dir) {
  const rel = norm(path.relative(path.resolve(root, dir), path.resolve(root, file)));
  return rel === '' || (!rel.startsWith('..') && !path.isAbsolute(rel));
}

export function decide(input, config = {}, root = process.cwd()) {
  const deny = (reason) => ({ decision: 'deny', reason });
  const ask = (reason) => ({ decision: 'ask', reason });
  const agent = input.agent_type || '';
  const t = input.tool_input || {};
  const dbBlocked = config.blockLocalDatabase !== false;

  if (typeof t.command === 'string') {
    const c = t.command;
    if (SECRET.test(c)) return deny('Command mein secret jaisa kuch dikh raha hai. Env variable use karo.');
    if (ENV_CMD.test(c)) return deny('.env ko padhna, copy ya commit karna band hai. .env.example use karo.');
    if (dbBlocked && DB_INSTALL.test(c)) return deny('Local SQLite package band hai. Hosted Turso/libSQL use karo.');
    if (agent === 'jaanchu' && QA_MUTATE.test(c)) return deny('Jaanchu files ya git nahi badalta. Finding report karo; fix Mistri karega.');
    for (const [re, what] of RISKY) if (re.test(c)) return ask(`Ritesh ki approval chahiye: ${what}.`);
    return null;
  }

  const file = t.file_path || t.notebook_path || '';
  if (file && ENV_NAME.test(path.basename(norm(file)))) return deny('.env sirf Ritesh khud dekhega aur bharega. .env.example use karo.');

  const text = [t.content, t.new_string, t.new_source, ...(t.edits || []).map((e) => e.new_string)].filter((x) => typeof x === 'string').join('\n');
  const writes = ['Write', 'Edit', 'MultiEdit', 'NotebookEdit'].includes(input.tool_name);
  if (!writes) return null;

  if ((agent === 'kaptaan' || agent === 'saathi') && !inside(root, file, 'ai-team')) return deny(`${agent} sirf ai-team/ mein likh sakta hai.`);
  if (agent === 'naksha' || agent === 'jaanchu') return deny(`${agent} read-only hai.`);
  if (SECRET.test(text)) return deny('File mein asli secret jaisa kuch hai. Env variable aur placeholder use karo.');
  if (dbBlocked && !/\.(?:md|mdx|txt|tex|lock)$/i.test(file) && LOCAL_DB.test(text)) return deny('Local SQLite, file DB ya in-memory DB band hai. Hosted Turso/libSQL use karo.');
  return null;
}

function main() {
  let result;
  try {
    const input = JSON.parse(fs.readFileSync(0, 'utf8'));
    const root = process.env.CLAUDE_PROJECT_DIR || input.cwd || process.cwd();
    let config = {};
    const cfg = path.join(root, 'ai-team', 'config.json');
    if (fs.existsSync(cfg)) config = JSON.parse(fs.readFileSync(cfg, 'utf8'));
    result = decide(input, config, root);
  } catch (e) {
    result = { decision: 'ask', reason: `Team guard check nahi kar paya (${e.message}). Khud dekh kar approve karo.` };
  }
  if (result) console.log(JSON.stringify({ hookSpecificOutput: { hookEventName: 'PreToolUse', permissionDecision: result.decision, permissionDecisionReason: result.reason } }));
}
if (process.argv[1] && fs.realpathSync(process.argv[1]) === fs.realpathSync(fileURLToPath(import.meta.url))) main();
