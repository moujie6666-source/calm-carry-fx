// Sandbox entrypoint for predicted-forex-week-01 (Node 22, standard library only).
// The grading sandbox has no network and no secrets; it only needs the
// bind-by-receipt file, so this copies PREDICTED.json from the repository
// root to the output directory. The live bot (bot.py) runs elsewhere.

import { copyFileSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';

const botDir = process.env.MAKEFUN_BOT_DIR ?? '/bot';
const outputDir = process.env.MAKEFUN_OUTPUT_DIR ?? '/output';

mkdirSync(outputDir, { recursive: true });
try {
  copyFileSync(join(botDir, 'PREDICTED.json'), join(outputDir, 'PREDICTED.json'));
  console.log('PREDICTED.json copied to output');
} catch (err) {
  console.error(`could not copy PREDICTED.json: ${(err as Error).message}`);
  process.exit(1);
}
