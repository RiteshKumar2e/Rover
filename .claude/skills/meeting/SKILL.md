---
name: meeting
description: Ritesh AI team ki poori meeting chalao - chhe agents project dekh kar apni baat rakhte hain, behas hoti hai, Ritesh decide karta hai, aur meeting screen par chalti hai.
argument-hint: "[meeting ka agenda]"
disable-model-invocation: true
---
Agenda: $ARGUMENTS

Tum meeting ke moderator ho. Ye asli meeting hai, skit nahi: agent ne jo kaha wahi likho. Poori meeting mein code ya project ki koi file mat badlo aur mat badalwao.

Agenda khaali ho toh sirf poochho ki kis baare mein meeting karni hai, aur ruk jao.

## 1. Sab apni baat rakhein
Agent tool se `naksha`, `khoji`, `mistri`, `jaanchu`, `saathi` aur `kaptaan` ko ek saath, parallel mein bulao. Har ek ko agenda do aur ye kaho:

> Ye meeting hai. Sirf padho; koi file mat badlo, koi lambi command mat chalao. Apne role se: (1) sabse zaroori 1-2 points, proof ke saath (`file:line`, log ya UNKNOWN), (2) sabse badi chinta, (3) kisi ek saathi ke liye sawaal. Kul 80 shabd. Agenda tumhare role se juda na ho toh ek line mein keh do. Handoff format mat do. Dost jaisi casual Hinglish mein, apne andaaz mein bolo. Sirf code padha ho toh "confirmed" nahi, "code se aisa lagta hai" bolo. Deadline ya risk khud se mat banao.

## 2. Behas
Jin points par agents sehmat nahi, ya jin sawaalon se faisla badal sakta hai, unhe sahi agent ke paas bhejo. Ek hi round, zyada se zyada 3 sawaal. Jhagda na ho toh banao mat.

## 3. Ritesh ka faisla
Ritesh ko 2-3 options, unka farak aur team ki salah dikhao, aur AskUserQuestion se faisla poochho. Uska jawab hi decision hai. Jawab na mile toh decision `PENDING` likho.

## 4. Meeting file
`ai-team/meetings/YYYY-MM-DD-chhota-naam.json` likho (date `date` command se lo):

    {
      "title": "Agenda chhote mein",
      "date": "YYYY-MM-DD",
      "lines": [
        {"who": "ritesh", "text": "Aaj ka agenda..."},
        {"who": "naksha", "text": "...", "evidence": "backend/auth.py:42"}
      ],
      "decisions": ["..."],
      "actions": [{"owner": "mistri", "task": "...", "done": "kaise pata chalega ki ho gaya"}],
      "open": ["jo abhi pata nahi"]
    }

- `who`: ritesh, naksha, khoji, mistri, jaanchu, saathi, kaptaan.
- 12 se 24 lines. Har line 1-2 chhote bolne layak vaakya, zyada se zyada 240 characters.
- Agent ki baat chhoti karo, matlab mat badlo. Naya number, proof ya asehmati mat jodo.
- Baatcheet dost jaisi casual Hinglish mein, har agent apne andaaz mein, chhote vaakya. "Bhai/yaar" 3-4 line mein ek baar. Mazaak chalega, par usse koi naya fact na bane.
- "Confirmed" sirf tab likho jab agent ne test chalaya ho. Deadline sirf wo jo Ritesh ne batayi ho; warna Kaptaan pooche.
- `decisions`, `actions`, `open`, severity, numbers aur `file:line` seedhe aur exact, casual nahi.
- `ritesh` ki line mein sirf wo jo usne sach mein kaha: agenda aur faisla.
- Evidence sirf wahi jo agent ne diya. Secrets ya personal data nahi.

## 5. Screen par chalao
`node .claude/skills/meeting/build.mjs <json file> --open`

Error aaye toh JSON theek karke dobara chalao. Phir Ritesh ko do: decision, action items, open sawaal, aur HTML file ka path. Kaam shuru mat karo; agla step `/team <pehla action>` batao.
