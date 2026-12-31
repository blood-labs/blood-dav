'use strict';

const { writeFileSync } = require('node:fs');
const { join } = require('node:path');
const assert = require('node:assert/strict');
const { exercise } = require('../exercise');

const { LEFT, RIGHT, LEFT_VERSION, RIGHT_VERSION, RUNNER_TEMP } = process.env;
assert.equal(LEFT_VERSION, 'v0.7.0');
assert.equal(RIGHT_VERSION, LEFT_VERSION);
writeFileSync(join(RUNNER_TEMP, 'tested-urls.json'), JSON.stringify([LEFT, RIGHT]));
exercise(LEFT, RIGHT).then(() => console.log('Both stores passed the independent WebDAV checks.'));
