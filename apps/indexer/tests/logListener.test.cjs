const assert = require('node:assert/strict');
const test = require('node:test');

process.env.DATABASE_URL = 'postgres://localhost/unused';
process.env.LOG_LEVEL = 'silent';

const { config } = require('../src/config');
const { LogListener } = require('../src/listeners/logListener');

test('Web3 bigint slots reach the parser and checkpoint without precision loss', async () => {
  const parsed = [];
  const checkpoints = [];
  const listener = new LogListener(
    {
      parseEvent(_logs, _program, _signature, slot) {
        parsed.push(slot);
        return { type: 'MarketCreated' };
      },
      validateEvent: () => true,
    },
    {
      async saveEvent() {},
      async updateIndexerState(_program, slot) {
        checkpoints.push(slot);
      },
    }
  );

  for (const slot of [42n, 9007199254740993n]) {
    await listener.handleLogs(
      { logs: [], signature: 'test', err: null },
      { slot },
      config.programs.marketFactory,
      'MarketFactory'
    );
  }

  assert.deepEqual(parsed, [42]);
  assert.deepEqual(checkpoints, [42]);
});
