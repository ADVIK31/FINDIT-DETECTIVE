import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import {
  assertFails,
  initializeTestEnvironment,
} from '@firebase/rules-unit-testing';

const rulesPath = path.resolve(import.meta.dirname, '..', 'storage.rules');
const rules = fs.readFileSync(rulesPath, 'utf8');

test('Storage rules deny direct client uploads and reads so all media goes through FastAPI signed URLs', async () => {
  const testEnv = await initializeTestEnvironment({
    projectId: 'findit-detective-rules-test',
    storage: { rules },
  });

  try {
    const unauthBucket = testEnv.unauthenticatedContext().storage();
    const studentBucket = testEnv.authenticatedContext('student-1').storage();
    const staffBucket = testEnv.authenticatedContext('staff-1', { role: 'staff' }).storage();

    const payload = new Uint8Array([0xff, 0xd8, 0xff, 0xe0]);

    for (const bucket of [unauthBucket, studentBucket, staffBucket]) {
      await assertFails(bucket.ref('private/reports/item-1.jpg').put(payload).then());
      await assertFails(bucket.ref('private/reports/item-1.jpg').getDownloadURL());
      await assertFails(bucket.ref('private/thumbs/item-1.webp').getDownloadURL());
      await assertFails(bucket.ref('public/hack.html').put(payload).then());
    }
  } finally {
    await testEnv.cleanup();
  }
});
