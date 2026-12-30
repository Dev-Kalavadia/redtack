#!/usr/bin/env node
'use strict';

// Use the same checked release installer as the shell distribution. Keep this
// prefix separate from both npm's bin directory and a standalone installation.
const { spawn, spawnSync } = require('node:child_process');
const { readlinkSync, accessSync, constants } = require('node:fs');
const { homedir } = require('node:os');
const { join } = require('node:path');
const { version } = require('../package.json');

const prefix = join(homedir(), '.local', 'share', 'redtack', 'npm');
const cli = join(prefix, 'bin', 'redtack');
const expected = join(prefix, 'share', 'redtack', 'releases', 'v' + version, 'redtack');

function installed() {
  try {
    if (readlinkSync(cli) !== expected) return false;
    accessSync(expected, constants.X_OK);
    return true;
  } catch {
    return false;
  }
}

if (!installed()) {
  // Never consume the client's first message or put setup text on MCP stdout.
  const setup = spawnSync('/bin/sh', [join(__dirname, '..', 'install.sh'), '--prefix', prefix], {
    stdio: ['ignore', 'ignore', 'inherit'],
  });
  if (setup.status !== 0 || !installed()) {
    console.error('RedTack setup failed. See https://github.com/Dev-Kalavadia/redtack/blob/main/docs/install.md');
    process.exit(1);
  }
}

const child = spawn(cli, process.argv.slice(2), { stdio: 'inherit' });
for (const signal of ['SIGTERM', 'SIGINT', 'SIGHUP']) {
  process.on(signal, () => child.kill(signal));
}
child.on('error', error => {
  console.error('Could not start RedTack:', error.message);
  process.exitCode = 1;
});
child.on('exit', code => { process.exitCode = code ?? 1; });
