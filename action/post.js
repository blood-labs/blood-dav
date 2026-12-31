'use strict';

const { isAbsolute, join } = require('node:path');
const { stop } = require('./server');

async function post() {
  const { STATE_blood_dav: state, RUNNER_TEMP: temp } = process.env;
  if (!state) return;
  const match = /^(blood-dav-[a-zA-Z0-9]{6}):([1-9]\d{0,9})$/.exec(state);
  if (!temp || !isAbsolute(temp) || !match || Number(match[2]) > 2147483647) {
    throw new Error('Invalid blood-dav job state');
  }
  await stop(join(temp, match[1]), Number(match[2]));
  console.log('Cleaned up blood-dav');
}

post().catch(error => {
  console.error('Could not clean up blood-dav:', error.message);
  process.exitCode = 1;
});
