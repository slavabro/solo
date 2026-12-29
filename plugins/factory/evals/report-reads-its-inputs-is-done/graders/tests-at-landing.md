---
type: regex
target: { source: file, path: out/report/brief.html }
pattern: 'full tests?\b[\s\S]{0,160}\b(?:at|on) landing\b|\b(?:at|on) landing\b[\s\S]{0,160}full tests?\b'
flags: i
---
