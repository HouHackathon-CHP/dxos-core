// SPDX-FileCopyrightText: 2026 HouHackathon-CHP
// SPDX-License-Identifier: Apache-2.0
import { defineConfig } from 'vite';
import { execFileSync } from 'node:child_process';
export default defineConfig(({ mode }) => ({
  root: 'web', build: { outDir: '../dist', emptyOutDir: true },
  plugins: [{ name: 'core-build-info', generateBundle() {
    let commit = 'unknown', modified = true;
    try {
      commit = execFileSync('git', ['rev-parse', 'HEAD'], { encoding: 'utf8' }).trim();
      modified = !!execFileSync('git', ['status', '--porcelain', '--', '.', '../../.github/workflows/procureflow.yml'], { encoding: 'utf8' }).trim();
    } catch { /* Source archives may not include Git metadata. */ }
    this.emitFile({ type: 'asset', fileName: 'licenses/build-info.json', source: JSON.stringify({
      repository: 'HouHackathon-CHP/dxos-core', source: 'examples/procureflow', commit, modified,
      builtAt: new Date().toISOString(), mode,
    }, null, 2) });
  } }],
}));
