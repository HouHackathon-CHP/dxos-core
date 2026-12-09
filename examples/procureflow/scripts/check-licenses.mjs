// SPDX-FileCopyrightText: 2026 HouHackathon-CHP
// SPDX-License-Identifier: Apache-2.0
import fs from 'node:fs';
const lock = JSON.parse(fs.readFileSync(new URL('../package-lock.json', import.meta.url)));
const allowed = new Set(['MIT', 'Apache-2.0', 'ISC', 'BSD-2-Clause', 'BSD-3-Clause', '0BSD', '(MIT OR Apache-2.0)', '(MIT AND Zlib)']);
for (const [path, metadata] of Object.entries(lock.packages)) {
  if (!allowed.has(metadata.license)) throw new Error(`Review license before use: ${path}: ${metadata.license}`);
}
if (lock.packages['node_modules/oidc-client-ts'].version !== '3.5.0' || lock.packages['node_modules/vite'].version !== '6.4.5') throw new Error('Review changed direct dependencies');
console.log(`PASS: ${Object.keys(lock.packages).length} npm license declarations checked`);
