'use strict';

const { readdirSync, appendFileSync } = require('node:fs');

const existing = readdirSync(process.env.RUNNER_TEMP).filter(n => /^blood-dav-/.test(n));
appendFileSync(process.env.GITHUB_STATE, 'before=' + JSON.stringify(existing) + '\n');
